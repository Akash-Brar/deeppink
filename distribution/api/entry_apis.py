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
def fqid_entry_api(request, entry_fqid):
    entry = get_object_or_404(Entry, id=entry_fqid)
    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)
    elif entry.visibility == Entry.Visibility.FRIENDS:
        if not request.user.is_authenticated or not hasattr(request.user, 'author') or not friends(request.user.author, entry.author):
            return Response(status=404)
    data = serialize(entry)

    return Response(data, status=200)

@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def single_entry_comment_api(request, author_serial, entry_serial, comment_fqid):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)
    comment = get_object_or_404(Comment, entry=entry, id=unquote(comment_fqid))
    
    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)
    if entry.visibility == Entry.Visibility.FRIENDS:
        if not request.user.is_authenticated or not friends(entry.author, request.user.author):
            return Response(status=404)
    
    return Response(CommentSerializer(comment).data)


@extend_schema(
    methods=['GET'],
    responses={
        (200, 'image/png'): OpenApiTypes.BINARY,
        (200, 'image/jpeg'): OpenApiTypes.BINARY,
        404: None,
    },
    description="Return the raw binary image content for an image entry.",
)
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def entry_image_api(request, author_serial, entry_serial):
    """
    Returns the raw binary image for entries.
    """
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)

    if entry.visibility == Entry.Visibility.FRIENDS and (not request.user.is_authenticated or not friends(request.user.author, author)): return Response(status=404)

    if entry.contentType == Entry.ContentType.PNG:
        mime = 'image/png'
    elif entry.contentType == Entry.ContentType.JPEG:
        mime = 'image/jpeg'

    else:
        return Response(status=404)

    raw_bytes = base64.b64decode(entry.content)
    return HttpResponse(raw_bytes, content_type=mime)

@extend_schema(methods=['GET'], responses=EntrySerializer(many=True), description="Get the recent entries paginated for the provided author.")
@extend_schema(methods=['POST'], request=EntrySerializer, responses={201: EntrySerializer}, description="Create a new entry for the author.")
@api_view(["POST", "GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def create_entry(request,author_serial):
    """
    POST: Create a new entry for the author
    GET: Get the recent entries paginated for the provided author. Only those visible to the requester based on their relation to the author.
    """  

    author = get_object_or_404(Author,serial=author_serial)

    if request.method == 'GET':
        try:
            page_number = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('size', 10))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"}, status=400)

        start = (page_number - 1) * page_size
        end = start + page_size

        request_author = None
        if request.user.is_authenticated and hasattr(request.user, "author"):
            request_author = request.user.author

        if request_author == author:
            allowed_vis = [
                Entry.Visibility.PUBLIC,
                Entry.Visibility.UNLISTED,
                Entry.Visibility.FRIENDS,
            ]
        else:
            allowed_vis = [Entry.Visibility.PUBLIC]

            if request_author and following(request_author, author):
                allowed_vis.append(Entry.Visibility.UNLISTED)

            if request_author and friends(author, request_author):
                allowed_vis.append(Entry.Visibility.FRIENDS)

        entries = Entry.objects.filter(author=author, visibility__in=allowed_vis).order_by('-published')[start:end]

        if not entries:
            return Response({'errors': f'No entries on page {page_number}'}, status=404)

        return Response(serialize(entries, many=True), status=200)

    if request.method == 'POST':
        if not request.user.is_authenticated:
            return Response({"detail": "Authentication required"}, status=401)

        current = get_object_or_404(Author, user=request.user)
        if current != author:
            return Response({"detail": "Not Allowed"}, status=403)
        
        title = request.data.get("title")
        content = request.data.get("content")
        if not title or not content:
            return Response({"detail": "title and content are required"}, status=400)
        content_type = request.data.get("contentType", Entry.ContentType.PLAIN)

        if content_type not in ALLOWED_CONTENT_TYPES:
            return Response({"detail": "Invalid contentType"}, status=400)
        
        visibility = request.data.get("visibility", Entry.Visibility.PUBLIC)
        if visibility not in [
            Entry.Visibility.PUBLIC,
            Entry.Visibility.UNLISTED,
            Entry.Visibility.FRIENDS,
        ]:
            return Response({"detail": "Invalid visibility"}, status=400)
        
        entry = Entry.objects.create(
            author=author,
            title=title,
            description=request.data.get("description", ""),
            content=content,
            contentType=content_type,
            visibility=visibility,
        )

        push_entry_to_followers(entry)

        return Response(EntrySerializer(entry).data,status = 201)


@extend_schema(methods=['GET'], responses=EntrySerializer, description="Retrieve an entry for a specific author.")
@extend_schema(methods=['PUT'], request=EntrySerializer, responses=EntrySerializer, description="Update a specific author's entry.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete a specific author's entry.")
@api_view(["GET", "PUT", "DELETE"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def entry_detail_crud(request, author_serial, entry_serial):
    """
    GET: Retrieve an Entry
    PUT: Update an existing Entry
    DELETE: Soft delete an Entry
    """
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, serial=entry_serial)

    if request.method == "GET":
        if entry.visibility == Entry.Visibility.DELETED:
            return Response({"detail": "Entry not found"}, status=404)

        if entry.visibility in [Entry.Visibility.PUBLIC, Entry.Visibility.UNLISTED]:
            return Response(EntrySerializer(entry, context={"request": request}).data, status=200)

        if entry.visibility == Entry.Visibility.FRIENDS:
            if not request.user.is_authenticated or not hasattr(request.user, 'author'):
                return Response({"detail": "Authentication required"}, status=401)
            
            request_author = request.user.author
            if request_author != author and not friends(author, request_author):
                return Response({"detail": "Entry not found"}, status=404)
                
            return Response(EntrySerializer(entry, context={"request": request}).data, status=200)

        return Response({"detail": "Entry not found"}, status=404)
    
    if not request.user.is_authenticated:
        return Response({"detail": "Authentication required"}, status=401)

    if entry.author != author:
        return Response({"detail": "Entry not found"}, status=404)

    me = get_object_or_404(Author, user=request.user)
    if me != author:
        return Response({"detail": "Not Allowed"}, status=403)

    previous_visibility = entry.visibility
    
    if request.method == "PUT":
        if entry.visibility == Entry.Visibility.DELETED:
            return Response({"detail": "Cannot edit a deleted entry"}, status=400)

        title = request.data.get("title")
        content = request.data.get("content")
        if not title or not content:
            return Response({"detail": "title and content are required"}, status=400)
        content_type = request.data.get("contentType", entry.contentType)

        if content_type not in ALLOWED_CONTENT_TYPES:
            return Response({"detail": "Invalid contentType"}, status=400)

        visibility = request.data.get("visibility", entry.visibility)
        if visibility not in [
            Entry.Visibility.PUBLIC,
            Entry.Visibility.UNLISTED,
            Entry.Visibility.FRIENDS,
            Entry.Visibility.DELETED,
        ]:
            return Response({"detail": "Invalid visibility"}, status=400)
        entry.visibility = visibility
        entry.contentType = content_type
        entry.title = title
        entry.content = content
        entry.description = request.data.get("description", entry.description)
        entry.save()

        push_entry_to_followers(entry, previous_visibility)

        return Response(EntrySerializer(entry).data, status=200)

    entry.visibility = Entry.Visibility.DELETED
    entry.save(update_fields=["visibility"])

    push_entry_to_followers(entry, previous_visibility)

    return Response(status=204)


@extend_schema(methods=['GET'], responses=EntrySerializer(many=True), description="Get a list of all entries by a specific author.")
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def my_entries_api(request, author_serial):
    """
    Get: Retrieve all available non-deleted Entries belonging to the author
    """
    if not request.user.is_authenticated:
        return Response({"detail": "Authentication required"}, status=401)

    author = get_object_or_404(Author, serial=author_serial)
    me = get_object_or_404(Author, user=request.user)

    if me != author:
        return Response({"detail": "Not Allowed"}, status=403)

    entries = (
        Entry.objects
        .filter(author=author)
        .exclude(visibility=Entry.Visibility.DELETED)
        .order_by("-published")
    )

    return Response(EntrySerializer(entries, many=True).data, status=200)


    


@extend_schema(methods=['GET'], responses=EntrySerializer(many=True), description="Get a list of public entries (paginated).")
@extend_schema(methods=['POST'], request=EntrySerializer, responses={201: EntrySerializer}, description="Create a new entry.")
@api_view(['GET', 'POST'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def entry_list_api(request):
    """List all entries or create a new entry"""
    if request.method == 'GET':
        # basic pagination via query params: ?page=1&size=10
        try:
            page = int(request.query_params.get('page', 1))
            size = int(request.query_params.get('size', 10))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"}, status=400)
        if size < 1: size = 10

        qs = Entry.objects.exclude(visibility='DELETED').order_by('-published')

        # Only public entries for the global list is a safe default
        qs = qs.filter(visibility='PUBLIC')

        count = qs.count()
        start = (page - 1) * size
        end = start + size
        page_qs = qs[start:end]

        src = EntrySerializer(
            page_qs,
            many=True,
            context={
                "request": request,
                "include_comment_src": True,  #
                "include_like_src": True,
            }
        ).data

        return Response({
            "type": "entries",
            "page_number": page,
            "size": size,
            "count": count,
            "src": src,
        })

    # Handle POST create entry
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)

    serializer = EntrySerializer(data=request.data, context={"request": request})
    if serializer.is_valid():
        author = get_object_or_404(Author, user=request.user)
        serializer.save(author=author)
        return Response(serializer.data, status=201)
    return Response(serializer.errors, status=400)


@extend_schema(methods=['GET'], responses=EntrySerializer, description="Retrieve a specific entry.")
@extend_schema(methods=['PUT'], request=EntrySerializer, responses=EntrySerializer, description="Update an existing entry.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete an entry.")
@api_view(['GET', 'PUT', 'DELETE'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def entry_detail_api(request, serial):
    """Retrieve, update or delete an entry"""
    entry = get_object_or_404(Entry, serial=serial)
    
    if request.method == 'GET':
        # Check if user can see this entry
        if entry.visibility == 'PUBLIC':
            serializer = EntrySerializer(entry)
            return Response(serializer.data)
        elif entry.visibility == 'UNLISTED':
            # Anyone with the link can see unlisted
            serializer = EntrySerializer(entry)
            return Response(serializer.data)
        elif entry.visibility == 'FRIENDS':
            # Check if authenticated and are friends
            if not request.user.is_authenticated:
                return Response({"error": "Authentication required for friends-only content"}, status=401)
            if not friends(entry.author, request.user.author):
                return Response({"error": "Friends only"}, status=403)
            serializer = EntrySerializer(entry)
            return Response(serializer.data)
        else:  # DELETED
            return Response({"error": "Entry not found"}, status=404)
    
    # PUT/DELETE require authentication and ownership
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    
    if request.user != entry.author.user:
        return Response({"error": "Permission denied"}, status=403)
    
    if request.method == 'PUT':
        serializer = EntrySerializer(entry, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    
    elif request.method == 'DELETE':
        # Soft delete - mark as deleted
        entry.visibility = 'DELETED'
        entry.save()
        return Response(status=204)


@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def fqid_entry_image_api(request, entry_fqid):
    entry = get_object_or_404(Entry, id=entry_fqid)
    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)
    elif entry.visibility == Entry.Visibility.FRIENDS:
        if not request.user.is_authenticated or not hasattr(request.user, 'author') or not friends(request.user.author, entry.author):
            return Response(status=404)
    if entry.contentType == Entry.ContentType.PNG:
        mime = 'image/png'
    elif entry.contentType == Entry.ContentType.JPEG:
        mime = 'image/jpeg'
    else:
        return Response(status=404)  # Not an image entry
    raw_bytes = base64.b64decode(entry.content)
    return HttpResponse(raw_bytes, content_type=mime)