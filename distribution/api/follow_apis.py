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
from urllib.parse import unquote, quote

from ..forms import AuthorRegistrationForm, EntryForm
from ..classes.models import RemoteNode, Author, Entry, Comment, Like, FollowRequest, Notification, HostedImage, InboxEntry
from ..classes.serializers import AuthorSerializer, AuthorProfileSerializer, EntrySerializer, CommentSerializer, LikeSerializer, FollowRequestSerializer, NotificationSerializer, HostedImageSerializer
from ..external_api import sync_github_activity
from ..helpers.utils import *

ALLOWED_CONTENT_TYPES = [
    Entry.ContentType.PLAIN,
    Entry.ContentType.MARKDOWN,
    Entry.ContentType.PNG,
    Entry.ContentType.JPEG,]

@extend_schema(methods=['GET'], responses=AuthorProfileSerializer, description="Get a list of all followers for this author.")
@api_view(['GET'])
def follower_list_api(request, author_serial):
    """
    GET: Get a list of all followers of this author
    """

    author = get_object_or_404(Author, serial=author_serial)

    serializer = AuthorProfileSerializer(author)

    # Comes serialized to data
    followers = serializer.data.get('followers', [])
    
    try:
        page = int(request.query_params.get('page', 1))
        size = int(request.query_params.get('size', 50))
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"}, status=400)
    
    start = (page - 1) * size
    end = start + size
    page_items = followers[start:end]

    return Response({
        'type':'followers',
        'page_number': page,
        'size': size,
        'count': len(page_items),
        'followers': page_items
    }, status=200)

@extend_schema(methods=['GET'], responses=AuthorSerializer, description="Check if a specific foreign author is a follower.")
@extend_schema(methods=['PUT'], request=None, responses={200: None}, description="Accept a foreign author as a follower.")
@extend_schema(methods=['DELETE'], request=None, responses={200: None}, description="Remove a foreign author as a follower.")
@api_view(["GET", "PUT", "DELETE"])
def follow_response_api(request, author_serial, foreign_author_fqid):
    """
    GET: Check if the foreign author is a follower of the author
    PUT: Accept a foreign author as a follower
    DELETE: Deny foreign author as a follower
    """

    author = get_object_or_404(Author, serial=author_serial)

    foreign_author = get_object_or_404(Author, id=unquote(foreign_author_fqid))

    if request.method=='GET':
        if foreign_author.remote:
            try:
                remote = RemoteNode.objects.get(host__icontains=foreign_author.host.rstrip('/').removesuffix('/api'))
                url = f"{foreign_author.id.rstrip('/')}/following/{quote(author.id, safe='')}"
                resp = send(remote.host, url)
                if resp:
                    author.followers.add(foreign_author)
                else:
                    author.followers.remove(foreign_author)
            except (RemoteNode.DoesNotExist, requests.exceptions.RequestException) as e:
                print(f"Could not sync follower state with remote node: {e}")

        if foreign_author in author.followers.all():
            foreign_serializer = AuthorSerializer(foreign_author)
            return Response(data=foreign_serializer.data, status=200)
        else:
            return Response({'errors':f'{foreign_author.displayName} is not a follower of {author.displayName}'}, status=404)

    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    elif request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)

    if request.method=='PUT':

        pending_requests = FollowRequest.objects.filter(actor=foreign_author, object=author)

        if not pending_requests.exists():
            return Response({"error": "No pending follow request found"}, status=404)

        author.followers.add(foreign_author)

        pending_ids = list(pending_requests.values_list('id', flat=True))
        pending_requests.delete()

        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(FollowRequest)
        Notification.objects.filter(recipient=author, content_type=ct, object_id__in=pending_ids).delete()

        return Response(status=200)
    
    if request.method=='DELETE':
        pending_requests = FollowRequest.objects.filter(actor=foreign_author, object=author)
        if pending_requests.exists():
            pending_ids = list(pending_requests.values_list('id', flat=True))
            pending_requests.delete()

            from django.contrib.contenttypes.models import ContentType
            ct = ContentType.objects.get_for_model(FollowRequest)
            Notification.objects.filter(recipient=author, content_type=ct, object_id__in=pending_ids).delete()

            # Also remove the follower relationship that was created when the request was sent
            author.followers.remove(foreign_author)
            return Response(status=200)

        if foreign_author in author.followers.all():
            author.followers.remove(foreign_author)
            return Response(status=200)
        else:
            return Response({'errors':f'{foreign_author.displayName} is not a follower of {author.displayName}'}, status=404)

@extend_schema(methods=['GET'], responses=AuthorSerializer(many=True), description="Get a list of all the users this author follows.")
@api_view(['GET'])
def following_list_api(request, author_serial):
    """
    GET: Get a list of all the users this user follows
    """
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)

    author = get_object_or_404(Author, serial=author_serial)
    

    following_authors = author.following.all()
    
    try:
        page = int(request.query_params.get('page', 1))
        size = int(request.query_params.get('size', 50))
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"}, status=400)
        
    start = (page - 1) * size
    end = start + size
    page_items = following_authors[start:end]
    
    serializer = AuthorSerializer(page_items, many=True)
    return Response({
        'type':'following',
        'page_number': page,
        'size': size,
        'count': len(serializer.data),
        'items': serializer.data
    }, status=200)

@extend_schema(methods=['GET'], responses=AuthorSerializer, description="Check if author_serial is following foreign_author.")
@extend_schema(methods=['PUT'], request=None, responses={200: None, 201: None}, description="Generates a follow request to foreign_author.")
@extend_schema(methods=['DELETE'], request=None, responses={204: None}, description="Unfollows foreign_author.")
@api_view(["GET", "PUT", "DELETE"])
def following_api(request, author_serial, foreign_author_fqid):
    """
    GET: Check if author_serial is following foreign_author
    PUT: Generates a follow request to foreign_author (and automatically assumes followed locally per spec)
    DELETE: Unfollows foreign_author
    """

    author = get_object_or_404(Author, serial=author_serial)
    foreign_author = get_object_or_404(Author, id=unquote(foreign_author_fqid))

    if request.method == 'GET':
        if foreign_author.remote:
            try:
                remote = RemoteNode.objects.get(host__icontains=foreign_author.host.rstrip('/').removesuffix('/api'))
                url = f"{foreign_author.id.rstrip('/')}/followers/{quote(author.id, safe='')}"
                resp = send(remote.host, url)
                if resp:
                    author.following.add(foreign_author)
                else:
                    author.following.remove(foreign_author)
                    FollowRequest.objects.filter(actor=author, object=foreign_author).delete()
            except (RemoteNode.DoesNotExist, requests.exceptions.RequestException) as e:
                print(f"Could not sync following state with remote node: {e}")

        if foreign_author in author.following.all():
            return Response(AuthorSerializer(foreign_author).data, status=200)
        else:
            return Response({'error': 'Not following'}, status=404)
            
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    elif request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)
        
    if request.method == 'PUT':
        if foreign_author in author.following.all():
            return Response({'error':'You are already following this author.'}, status=409)
        
        author.following.add(foreign_author)
        
        follow_request = FollowRequest(
            actor=author,
            object=foreign_author,
            summary=f"{author.displayName} wants to follow {foreign_author.displayName}"
        )
        
        if foreign_author.remote:
            target_url = f"{foreign_author.id.rstrip('/')}/inbox"
            result = send(foreign_author.host, target_url, serialize(follow_request), Methods.POST)
            if not result:
                author.following.remove(foreign_author)
                return Response({"error": "Remote node unavailable"}, status=502)
            follow_request.save()   # only save if we successfully got a response
        else:
            follow_request.save()
            Notification.objects.create(recipient=foreign_author, content=follow_request)
            
        return Response(status=201)
        
    if request.method == 'DELETE':
        if foreign_author in author.following.all():
            author.following.remove(foreign_author)
            
            # If there's an outbound follow request locally (for local users), delete it.
            FollowRequest.objects.filter(actor=author, object=foreign_author).delete()
            return Response(status=204)
        else:
            return Response({'error': 'Not following'}, status=404)

@extend_schema(methods=['GET'], responses=FollowRequestSerializer(many=True), description="Get a list of follow requests for this author.")
@api_view(["GET"])
def follow_request_list_api(request, author_serial):
    """
    GET: Used by AUTHOR_SERIAL to check who wants to follow them through the API
    """
    author = get_object_or_404(Author, serial=author_serial)
    
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)
        
    requests = FollowRequest.objects.filter(object=author)
    serializer = FollowRequestSerializer(requests, many=True)
    return Response({
        "type": "follow_requests",
        "items": serializer.data
    }, status=200)

@extend_schema(methods=['GET'], responses={200: None, 404: None}, description="Check if author_serial has a pending outgoing follow request to foreign_author.")
@extend_schema(methods=['DELETE'], responses={204: None, 404: None}, description="Cancel an outgoing follow request that you sent to foreign_author.")
@api_view(["GET", "DELETE"])
@permission_classes([IsAuthenticated])
def outbound_follow_request_api(request, author_serial, foreign_author_fqid):
    """
    GET: Check if author_serial has a pending outgoing follow request to foreign_author.
    DELETE: Cancel an outgoing pending follow request that author sent to foreign_author.
    """
    author = get_object_or_404(Author, serial=author_serial)

    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)

    foreign_author = get_object_or_404(Author, id=unquote(foreign_author_fqid))
    fol_req = FollowRequest.objects.filter(actor=author, object=foreign_author)

    if request.method == 'GET':
        if fol_req.exists():
            return Response(FollowRequestSerializer(fol_req.first()).data, status=200)
        return Response({"error": "No pending follow request found."}, status=404)

    if not fol_req.exists():
        return Response({"error": "No pending follow request found."}, status=404)

    type = ContentType.objects.get_for_model(FollowRequest)
    deleted_count, _ = Notification.objects.filter(content_type=type, object_id=fol_req.first().id).delete()

    deleted_count, _ = fol_req.delete()

    # Remove the following relationship that was created when the request was sent
    author.following.remove(foreign_author)
    return Response(status=204)