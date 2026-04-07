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
import re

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

@login_required(login_url='/login/')
def inbox_view(request):

    author = Author.objects.get(user=request.user)
    entry_type = ContentType.objects.get_for_model(Entry)
    follow_type = ContentType.objects.get_for_model(FollowRequest)

    all_notifications = Notification.objects.filter(
        recipient=request.user.author
    ).exclude(content_type=entry_type).order_by('-timestamp')

    follow_notifications = all_notifications.filter(content_type=follow_type)
    activity_notifications = all_notifications.exclude(content_type=follow_type)

    activity_with_urls = []
    for notif in activity_notifications:
        post_url = None
        content = notif.content
        if isinstance(content, Like):
            match = re.search(r'/api/authors/([^/]+)/entries/([^/]+)/?$', content.object_url)
            if match:
                post_url = f"/authors/{match.group(1)}/entries/{match.group(2)}/"
        elif isinstance(content, Comment):
            try:
                post_url = f"/authors/{content.entry.author.serial}/entries/{content.entry.serial}/"
            except Exception:
                pass
        activity_with_urls.append({'notification': notif, 'post_url': post_url})

    return render(request, 'distribution/inbox.html', {
        'follow_notifications': follow_notifications,
        'activity_with_urls': activity_with_urls,
        'author': author,
    })    

def stream_view(request):
    if request.user.is_authenticated:
        try:
            current_author = Author.objects.get(user=request.user)
            following_authors = current_author.following.all()
            friend_authors = [
                author for author in following_authors
                if friends(current_author, author)
            ]

            if not request.user.is_staff:
                entries = Entry.objects.exclude(
                    visibility=Entry.Visibility.DELETED
                ).filter(
                    Q(visibility=Entry.Visibility.PUBLIC) |
                    Q(visibility=Entry.Visibility.UNLISTED, inboxes__recipient=current_author, author__in=following_authors) |
                    Q(visibility=Entry.Visibility.FRIENDS, author__in=friend_authors) |
                    Q(author=current_author)
                ).distinct().order_by('-published')
            else:
                entries = Entry.objects.all().order_by('-published')

        except Author.DoesNotExist:
            entries = Entry.objects.filter(
                visibility=Entry.Visibility.PUBLIC
            ).order_by('-published')
            current_author = None
    else:
        # Not logged in - only public entries
        entries = Entry.objects.filter(
            visibility=Entry.Visibility.PUBLIC
        ).order_by('-published')
        current_author = None

    for entry in entries:
        if entry.contentType == "text/markdown":
            entry.rendered_content = commonmark(entry.content)
        else:
            entry.rendered_content = entry.content

    return render(request, 'distribution/stream.html', {
        'entries': entries,
        'current_author': current_author
    })

