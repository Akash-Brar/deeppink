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
def fqid_entry_comments_api(request, entry_fqid):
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
    qs = entry.comments.all().order_by('-published')
    count = qs.count()
    start = (page - 1) * size
    src = serialize(qs[start:start + size], many=True)
    return Response({
        'type': 'comments',
        'id': f'{entry.id}/comments',   # API URL
        'web': entry.web,               # HTML page URL
        'page_number': page,
        'size': size,
        'count': count,
        'src': src,
    }, status=200)


@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def fqid_author_commented_api(request, author_fqid):
    author = get_object_or_404(Author, id=author_fqid)
    
    qs = Comment.objects.filter(author=author).exclude(
        entry__visibility=Entry.Visibility.DELETED
    ).order_by('-published')
    
    # Local authenticated users can see everything
    if request.user.is_authenticated and hasattr(request.user, 'author'):
        pass
    # Remote node or unathenticated people get just public and unlisted
    else:
        qs = qs.filter(
            entry__visibility__in=[Entry.Visibility.PUBLIC, Entry.Visibility.UNLISTED]
        )
    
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
        'type': 'comments',
        'page_number': page,
        'size': size,
        'count': len(src),
        'src': src
    })


@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def fqid_commented_api(request, comment_fqid):
    comment = get_object_or_404(Comment, id=comment_fqid)
    entry = comment.entry
    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)
    if entry.visibility == Entry.Visibility.FRIENDS:
        if not request.user.is_authenticated or not hasattr(request.user, 'author') or not friends(request.user.author, entry.author):
            return Response(status=404)
    return Response(serialize(comment), status=200)

    
@extend_schema(methods=['GET'], responses=CommentSerializer(many=True), description="List all comments globally.")
@extend_schema(methods=['POST'], request=CommentSerializer, responses={201: CommentSerializer}, description="Create a new comment globally.")
@api_view(['GET', 'POST'])
def comment_list_api(request):
    """List all comments or create a new comment"""
    if request.method == 'GET':
        comments = Comment.objects.all()
        serializer = CommentSerializer(comments, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)
            
        serializer = CommentSerializer(data=request.data)
        if serializer.is_valid():
            author = get_object_or_404(Author, user=request.user)
            serializer.save(author=author)

            send(author.host, f"{author.id.rstrip('/')}/inbox", serializer.data, Methods.POST)

            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

@extend_schema(methods=['GET'], responses={200:None, 204:None, 404:None}, description="Check if an author has already liked a comment. 200=No, 204=Yes, 404=No Entry")
@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def comment_like_check_api(request, author_serial, entry_serial, comment_fqid, actor_serial):
    actor = request.user.author
    comment = get_object_or_404(Comment, id=unquote(comment_fqid))

    doesLikeExist = Like.objects.filter(object_url=comment.id, author=actor).exists()

    return Response(status=204 if doesLikeExist else 200)



@extend_schema(methods=['GET'], responses=CommentSerializer, description="Retrieve a specific comment.")
@extend_schema(methods=['PUT'], request=CommentSerializer, responses=CommentSerializer, description="Update a specific comment.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete a specific comment.")
@api_view(['GET', 'PUT', 'DELETE'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def comment_detail_api(request, serial):
    """Retrieve, update or delete a comment"""
    comment = get_object_or_404(Comment, serial=serial)
    
    if request.method == 'GET':
        serializer = CommentSerializer(comment)
        return Response(serializer.data)
    
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    
    if request.user != comment.author.user:
        return Response({"error": "Permission denied"}, status=403)
    
    if request.method == 'PUT':
        serializer = CommentSerializer(comment, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    
    elif request.method == 'DELETE':
        comment.delete()
        return Response(status=204)


@extend_schema(methods=['GET'], responses=CommentSerializer(many=True), description="Get a paginated list of comments for an entry.")
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def entry_comments_api(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)

    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    # Determine if likes should be included based on visibility
    include_like_src = entry.visibility in ["PUBLIC", "UNLISTED"]

    if entry.visibility == "FRIENDS":
        include_like_src = False
        if request.user.is_authenticated and hasattr(request.user, 'author'):
            request_author = request.user.author
            if not friends(author, request_author): return Response(status=404)

    if request.method == "GET":
        page = 0
        size = 0
        try:
            page = int(request.query_params.get('page', 1))
            if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
            size = int(request.query_params.get('size', 10))
            if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"})
        if page < 1:
            page = 1
        if size < 1:
            size = 5

        qs = Comment.objects.filter(entry=entry).order_by("-published")
        count = qs.count()

        start = (page - 1) * size
        end = start + size
        page_qs = qs[start:end]

        src = CommentSerializer(
            page_qs,
            many=True,
            context={"request": request, "include_like_src": include_like_src},
        ).data

        return Response({
            "type": "comments",
            "web": entry.web,
            "id": f"{entry.id}/comments",
            "page_number": page,
            "size": size,
            "count": count,
            "src": src,
        })


@extend_schema(methods=['GET'], responses=LikeSerializer(many=True), description="Get a list of likes for a specific comment.")
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def comment_likes_api(request, author_serial, entry_serial, comment_fqid):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)
    comment = get_object_or_404(Comment, entry=entry, id=unquote(comment_fqid))

    if not can_view_entry(request.user, entry):
        return Response(status=404)

    page = 0
    size = 0
    try:
        page = int(request.query_params.get('page', 1))
        size = int(request.query_params.get('size', 10))
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"})
    if page < 1: page = 1
    if size < 1: size = 50

    qs = Like.objects.filter(object_url=comment.id).order_by("-published")

    count = qs.count()

    start = (page - 1) * size
    end = start + size
    page_qs = qs[start:end]

    src = LikeSerializer(page_qs, many=True, context={"request": request}).data

    return Response({
        "type": "likes",
        "web": comment.web or entry.web,
        "id": f"{comment.id}/likes",
        "page_number": page,
        "size": size,
        "count": count,
        "src": src,
    })

@extend_schema(
    methods=['GET'],
    responses=OpenApiTypes.OBJECT,
    description="Get a paginated list of likes made by this author.",
)
@extend_schema(
    methods=['POST'],
    request=inline_serializer(  # Found this serializer thinig to be able to make custom request formats
        name="LikeCreateRequest",
        fields={
            "object": drf_serializers.CharField(),
        },
    ),
    responses={201: LikeSerializer, 400: OpenApiTypes.OBJECT},
    description="Create a like for an entry or comment on behalf of this author.",
)
@api_view(["GET", 'POST'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def liked_list_api(request, author_serial):
    """
    GET: a list of likes by AUTHOR_SERIAL
    """
    author = get_object_or_404(Author, serial=author_serial)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)

        if request.user.author != author:
            return Response({"error": "Permission denied"}, status=403)

        object_id = request.data.get("object", "")

        if not object_id: return Response({"error":"object required"}, status=400)

        # Stop duplicate liking
        if Like.objects.filter(object_url=object_id, author=author): return Response(status=409)

        entry_exists = Entry.objects.filter(id=object_id).exists()
        comment_exists = Comment.objects.filter(id=object_id).exists()

        if not entry_exists and not comment_exists: return Response(status=404)

        like = Like.objects.create(object_url=object_id, author=author)

        if entry_exists:
            entry = Entry.objects.get(id=object_id)
            if not can_view_entry(request.user, entry): return Response(status=404)
            foreign_author = entry.author
        else:
            comment = Comment.objects.get(id=object_id)
            if not can_view_entry(request.user, comment.entry): return Response(status=404)
            foreign_author = comment.entry.author
        
        if foreign_author.remote: send(foreign_author.host, f"{foreign_author.id.rstrip('/')}/inbox/", serialize(like))

        return Response(serialize(like), status=201)


    qs = Like.objects.filter(author=author).order_by("-published")

    visible_likes = [like for like in qs if can_view_like(request.user, like)]
    
    try:
        page = int(request.query_params.get('page', 1))
        size = int(request.query_params.get('size', 50))
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"})
    if page < 1: page = 1
    if size < 1: size = 50
    
    count = len(visible_likes)
    start = (page - 1) * size
    end = start + size
    page_qs = visible_likes[start:end]

    src = LikeSerializer(page_qs, many=True, context={"request": request}).data

    return Response({
        "type": "likes",
        "page_number": page,
        "size": size,
        "count": count,
        "src": src,
    })

@extend_schema(methods=['GET'], responses=LikeSerializer, description="Get a specific like made by this author.")
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def liked_detail_api(request, author_serial, like_serial):
    author = get_object_or_404(Author, serial=author_serial)
    like = get_object_or_404(Like, author=author, serial=like_serial)
    
    return Response(LikeSerializer(like).data)

@extend_schema(methods=['GET'], responses=CommentSerializer(many=True), description="Get a list of comments made by this author.")
@extend_schema(methods=['POST'], request=CommentSerializer, responses={201: CommentSerializer}, description="Create a new comment locally.")
@api_view(["GET", "POST"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def commented_list_api(request, author_serial):
    author = get_object_or_404(Author, serial=author_serial)
    
    if request.method == "GET":
        is_public = Q(entry__visibility__in=['PUBLIC', 'UNLISTED'])
        
        visible_conditions = is_public

        if request.user.is_authenticated:
            is_owner = Q(entry__author=request.user.author)
            
            is_friend = Q(
                entry__visibility='FRIENDS',
                entry__author__followers=request.user.author,
                entry__author__following=request.user.author
            )
        
            visible_conditions |= is_owner | is_friend

        qs = Comment.objects.filter(
            visible_conditions,
            author=author
        ).order_by("-published").distinct()
        
        try:
            page = int(request.query_params.get('page', 1))
            size = int(request.query_params.get('size', 50))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"})
        if page < 1: page = 1
        if size < 1: size = 50
        
        start = (page - 1) * size
        end = start + size
        page_qs = qs[start:end]
        
        src = serialize(page_qs, many=True, context={"request": request})
        return Response({
            'type': 'comments',
            'page_number': page,
            'size': size,
            'count': len(src),
            'src':src
        }, status=200)    # Commented api should just list them paginated not all that extra info, that's for entry based comment API

    elif request.method == "POST":
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)
            
        commenter = request.user.author
            
        comment_text = request.data.get("comment", "")
        content_type = request.data.get("contentType", "text/markdown")
        
        # Accommodate object or object_url depending on payloads (I originally did object_url and object but realized it has to be entry but keeping the other just in case)
        entry_id = request.data.get("entry") or request.data.get("object") or request.data.get("object_url")
        
        if not comment_text:
            return Response({"error": "comment is required"}, status=400)
            
        if not entry_id:
            return Response({"error": "entry is required"}, status=400)
            
        entry = Entry.objects.filter(id=entry_id).first()
        if not entry:
            return Response({"error": "Target entry not found"}, status=404)
        
        if entry.visibility == Entry.Visibility.FRIENDS and not friends(commenter, entry.author): return Response(status=403)
            
        comment = Comment.objects.create(
            author=commenter,
            entry=entry,
            comment=comment_text,
            contentType=content_type,
            web=entry.web,
        )

        # If the other is from a remote node we send it off to their inbox, otherwise just make a notification here
        if entry.author.remote:
            target_url = f"{entry.author.id.rstrip('/')}/inbox"
            send(entry.author.host, target_url, serialize(comment))
        else:
            Notification.objects.create(
                recipient=entry.author,
                content=comment
            )

        out = CommentSerializer(
            comment,
            context={"request": request},
        ).data

        return Response(out, status=201)

@extend_schema(methods=['GET'], responses=CommentSerializer, description="Get a specific comment made by this author.")
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def commented_detail_api(request, author_serial, comment_serial):
    author = get_object_or_404(Author, serial=author_serial)
    comment = get_object_or_404(Comment, author=author, serial=comment_serial)
    if comment.entry.visibility == Entry.Visibility.FRIENDS and (not request.user.is_authenticated or not friends(comment.entry.author, request.user.author)):
            return Response(status=403)
    return Response(CommentSerializer(comment, context={"request": request}).data)