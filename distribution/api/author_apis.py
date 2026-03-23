from django.http import Http404, HttpResponseForbidden, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Q
from django.contrib.contenttypes.models import ContentType
import requests, base64

from drf_spectacular.utils import extend_schema, inline_serializer
from drf_spectacular.types import OpenApiTypes

from rest_framework.decorators import api_view, parser_classes, permission_classes, authentication_classes
from rest_framework.authentication import BasicAuthentication, SessionAuthentication
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework import serializers as drf_serializers

from commonmark import commonmark
from urllib.parse import unquote

from ..forms import AuthorRegistrationForm, EntryForm
from ..classes.models import RemoteNode, Author, Entry, Comment, Like, FollowRequest, Notification, HostedImage, InboxEntry
from ..classes.serializers import AuthorSerializer, AuthorProfileSerializer, EntrySerializer, CommentSerializer, LikeSerializer, FollowRequestSerializer, NotificationSerializer, HostedImageSerializer
from ..external_api import sync_github_activity
from ..helpers.utils import *
from urllib.parse import unquote

ALLOWED_CONTENT_TYPES = [
    Entry.ContentType.PLAIN,
    Entry.ContentType.MARKDOWN,
    Entry.ContentType.PNG,
    Entry.ContentType.JPEG,]

@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def fqid_author_api(request, author_fqid):
    author = get_object_or_404(Author, id=author_fqid)
    data = serialize(author)

    return Response(data, status=200)

@extend_schema(methods=['GET'], responses=AuthorSerializer(many=True), description="List all authors on this node.")
@extend_schema(methods=['POST'], request=AuthorSerializer, responses={201: AuthorSerializer}, description="Create a new author profile.")
@api_view(['GET', 'POST'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def author_list_api(request):
    """List all authors or create a new author"""
    if request.method == 'GET':

        try:
            page_number = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('size', 10))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"}, status=400)

        # 0-indexed start and end from 1-indexed param
        start = (page_number - 1) * page_size
        end = start + page_size  # Exclusive

        authors = Author.objects.all()[start:end]
        

        return Response({
            'type': 'authors',
            'authors':serialize(authors, many=True)
        })
    
    elif request.method == 'POST':
        serializer = AuthorSerializer(data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save(host=f"{request.scheme}://{request.get_host()}/")
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)


@extend_schema(methods=['GET'], responses=AuthorSerializer, description="Retrieve a specific author's profile.")
@extend_schema(methods=['PUT'], request=AuthorSerializer, responses=AuthorSerializer, description="Update an author's profile.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete an author.")
@api_view(['GET', 'PUT', 'DELETE'])
@parser_classes([MultiPartParser, FormParser])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def author_detail_api(request, serial):
    """Retrieve, update or delete an author"""
    author = get_object_or_404(Author, serial=serial)
    serializer = AuthorSerializer(author, context={"request": request})
    
    if request.method == 'GET':
        serializer = AuthorSerializer(author)
        return Response(serializer.data)
    
    # Check if user is authenticated and owns this author
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    
    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)
    
    if request.method == 'PUT':
        data = request.data.copy()

        serializer = AuthorSerializer(author, data=data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        serializer.save()

        if "profileImage" in request.FILES:
            content_type, encoded, error = _encode_profile_image(request.FILES["profileImage"])
            if error:
                return Response({"profileImage": [error]}, status=400)

            author.profileImage = encoded
            author.profileImageContentType = content_type
            author.save(update_fields=["profileImage", "profileImageContentType"])

        return Response(AuthorSerializer(author, context={"request": request}).data)
    
    elif request.method == 'DELETE':
        # Soft delete - deactivate user instead
        author.user.is_active = False
        author.user.save()
        return Response(status=204)