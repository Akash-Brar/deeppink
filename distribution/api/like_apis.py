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
from rest_framework.permissions import IsAuthenticated, IsAuthenticated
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



@extend_schema(methods=['GET'], responses=LikeSerializer(many=True), description="Get paginated likes for an entry identified by FQID.")
@api_view(['GET'])
def fqid_entry_likes_api(request, entry_fqid):
    entry = get_object_or_404(Entry, id=entry_fqid)
    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)
    elif entry.visibility == Entry.Visibility.FRIENDS:
        if not request.user.is_authenticated or not hasattr(request.user, 'author') or not friends(request.user.author, entry.author):
            return Response(status=404)
    try:
        page = int(request.query_params.get('page', 1))
        size = int(request.query_params.get('size', 5))
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"}, status=400)
    qs = Like.objects.filter(object_url=entry.id).order_by('-published')
    count = qs.count()
    start = (page - 1) * size
    src = serialize(qs[start:start + size], many=True)
    return Response({
        'type': 'likes',
        'id': f'{entry.id}/likes',   # API URL
        'web': entry.web,               # HTML page URL
        'page_number': page,
        'size': size,
        'count': count,
        'src': src,
    }, status=200)

@extend_schema(methods=['GET'], responses=LikeSerializer(many=True), description="Get paginated likes made by an author identified by FQID.")
@api_view(['GET'])
def fqid_author_liked_api(request, author_fqid):
    author = get_object_or_404(Author, id=author_fqid)
    qs = Like.objects.filter(author=author).order_by('-published')
    
    try:
        page = int(request.query_params.get('page', 1))
        size = int(request.query_params.get('size', 50))
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"}, status=400)
        
    start = (page - 1) * size
    end = start + size
    page_qs = qs[start:end]
    
    src = serialize(page_qs, many=True)
    return Response({
        'type': 'likes',
        'page_number': page,
        'size': size,
        'count': len(src),
        'src': src
    })

@extend_schema(methods=['GET'], responses=LikeSerializer, description="Retrieve a like by its fully-qualified ID (FQID).")
@api_view(['GET'])
def fqid_liked_api(request, like_fqid):
    like = get_object_or_404(Like, id=like_fqid)
    
    # Check if the liked object is accessible
    entry = Entry.objects.filter(id=like.object_url).first()
    if entry:
        if entry.visibility == Entry.Visibility.DELETED:
            return Response(status=404)
        if entry.visibility == Entry.Visibility.FRIENDS:
            if not request.user.is_authenticated or not hasattr(request.user, 'author') or not friends(request.user.author, entry.author):
                return Response(status=404)
    else:
        # Could be a a comment or an entry
        comment = Comment.objects.filter(id=like.object_url).first()
        if comment:
            entry = comment.entry
            if entry.visibility == Entry.Visibility.DELETED:
                return Response(status=404)
            if entry.visibility == Entry.Visibility.FRIENDS:
                if not request.user.is_authenticated or not hasattr(request.user, 'author') or not friends(request.user.author, entry.author):
                    return Response(status=404)
    
    return Response(serialize(like), status=200)



@extend_schema(methods=['GET'], responses=LikeSerializer(many=True), description="Get a list of likes for a specific entry.")
@api_view(["GET"])
def entry_likes_api(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    if entry.visibility == Entry.Visibility.DELETED or (entry.visibility == Entry.Visibility.FRIENDS and (not request.user.is_authenticated or not friends(author, request.user.author))):
        return Response(status=404)

    page = 0
    size = 0
    try:
        page = int(request.query_params.get('page', 1))
        if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
        size = int(request.query_params.get('size', 10))
        if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"})
    if page < 1: page = 1
    if size < 1: size = 50

    qs = Like.objects.filter(object_url=entry.id).order_by("-published")
    count = qs.count()

    start = (page - 1) * size
    end = start + size
    page_qs = qs[start:end]

    src = LikeSerializer(page_qs, many=True, context={"request": request}).data

    return Response({
        "type": "likes",
        "web": entry.web,
        "id": f"{entry.id}/likes",
        "page_number": page,
        "size": size,
        "count": count,
        "src": src,
    })


@extend_schema(methods=['GET'], responses={200:None, 204:None, 404:None}, description="Check if an author has already liked a post. 200=No, 204=Yes, 404=No Entry")
@api_view(['GET'])
def entry_like_check_api(request, author_serial, entry_serial, actor_serial):
    author = Author.objects.filter(serial=actor_serial).first()
    if not author:
        return Response(status=404)
    entry = get_object_or_404(Entry, serial=entry_serial)

    # make sure they can't check for entries they can't see
    if not can_view_entry(request.user, entry):
        return Response(status=404)

    doesLikeExist = Like.objects.filter(object_url=entry.id, author=author).exists()

    return Response(status=204 if doesLikeExist else 200)