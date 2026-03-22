
from django.http import Http404,HttpResponseForbidden, HttpResponse
from django.shortcuts import render, redirect
from .forms import AuthorRegistrationForm
from .models import RemoteNode, Author, Entry, Comment, Like, FollowRequest, Notification, HostedImage
from django.contrib.auth.decorators import login_required, user_passes_test
from rest_framework.decorators import api_view, parser_classes, permission_classes, authentication_classes
from rest_framework.response import Response
from rest_framework.authentication import BasicAuthentication, SessionAuthentication
from rest_framework.parsers import MultiPartParser, FormParser
from drf_spectacular.utils import extend_schema #this is so swagger can understand the serializers
from rest_framework.permissions import IsAuthenticated
from .serializers import AuthorSerializer, AuthorProfileSerializer, EntrySerializer, CommentSerializer, LikeSerializer, FollowRequestSerializer, NotificationSerializer, HostedImageSerializer
from django.shortcuts import get_object_or_404
from .external_api import sync_github_activity
import requests,base64
from django.db.models import Q
from .forms import AuthorRegistrationForm, EntryForm
from django.http import Http404
from commonmark import commonmark
from django.contrib import messages
from django.db.models import Q
from .forms import AuthorRegistrationForm, EntryForm

from .utils import serialize, serializer, send, friends, status, push_entry_to_followers, following
from urllib.parse import unquote

@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def fqid_author_api(request, author_fqid):
    author = get_object_or_404(Author, id=author_fqid)
    data = serialize(author)

    return Response(data, status=200)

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

@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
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
