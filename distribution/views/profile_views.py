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

ALLOWED_CONTENT_TYPES = [
    Entry.ContentType.PLAIN,
    Entry.ContentType.MARKDOWN,
    Entry.ContentType.PNG,
    Entry.ContentType.JPEG,]

def profile_view(request, serial):
    """
    This renders the public html profile page for a specific author. It will also include their public entries.
    """

    profile_author = get_object_or_404(Author, serial=serial)

    sync_github_activity(profile_author) # fetch latest github activity for this author and save as entries before rendering profile

    public_entries = Entry.objects.filter(author=profile_author, visibility=Entry.Visibility.PUBLIC).order_by("-published")

    is_owner = request.user.is_authenticated and profile_author.user == request.user

    for entry in public_entries:
        if entry.contentType == "text/markdown":
            entry.rendered_content = commonmark(entry.content)
        else:
            entry.rendered_content = entry.content
    
    follower_count = profile_author.followers.count()
    following_count = profile_author.following.count()

    context = {
        "profile_author": profile_author,
        "entries": public_entries,
        "is_owner": is_owner,
        "status": status(request.user.author, profile_author) if request.user.is_authenticated else None,
        "follower_count": follower_count,
        "following_count": following_count,
    }

    return render(request, 'distribution/profile.html', context)

@login_required(login_url='/login/')
def profile_edit_view(request, serial):
    author = get_object_or_404(Author, serial=serial)

    if request.user != author.user:
        return redirect("distribution:profile", serial=serial)

    if request.method == "POST":
        author.displayName = request.POST.get("displayName", author.displayName).strip()
        author.description = request.POST.get("description", author.description)

        old_github = author.github
        new_github = request.POST.get("github", "").strip()
        if new_github == "":
            author.github = None

        if old_github != new_github:
            # Deleting all entries by this author that have a github_id
            Entry.objects.filter(author=author, github_id__isnull=False).delete()
            author.github = new_github

        if "profileImage" in request.FILES:
            content_type, encoded, error = encode_uploaded_image(request.FILES["profileImage"])
            if error:
                messages.error(request, error)
                return redirect("distribution:profile", serial=serial)

            author.profileImage = encoded
            author.profileImageContentType = content_type

        author.save(web_root=request.build_absolute_uri('/'))
        return redirect("distribution:profile", serial=serial)
    
    return redirect("distribution:profile", serial=serial)