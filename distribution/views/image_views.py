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

@login_required
@user_passes_test(lambda u: u.is_staff)
def image_upload_page(request):
    if request.method == "POST":
        image_file = request.FILES.get("image")
        alt = request.POST.get("alt", "")

        if not image_file:
            return render(request, "distribution/image_upload.html", {
                "error": "Please choose an image.",
                "hosted_images": HostedImage.objects.order_by("-published"),
            })

        author, _ = Author.objects.get_or_create(
            user=request.user,
            defaults={
                "displayName": request.user.username,
                "host": request.build_absolute_uri("/").rstrip("/"),
            }
        )

        content_type, encoded, error = encode_uploaded_image(image_file)
        if error:
            return render(request, "distribution/image_upload.html", {
                "error": error,
                "hosted_images": HostedImage.objects.order_by("-published"),
            })

        hosted = HostedImage.objects.create(
            uploader=author,
            contentType=content_type,
            content=encoded,
            alt=alt,
        )

        img_url = request.build_absolute_uri(f"/api/images/{hosted.serial}/content/")
        md = f"![{alt}]({img_url})" if alt else f"![]({img_url})"

        request.session["uploaded_image_markdown"] = md
        return redirect("distribution:image-upload-page")

    markdown = request.session.pop("uploaded_image_markdown", None)

    return render(request, "distribution/image_upload.html", {
        "markdown": markdown,
        "hosted_images": HostedImage.objects.order_by("-published"),
    })

@login_required
@user_passes_test(lambda u: u.is_staff)
def delete_hosted_image_page(request, serial):
    """Delete a hosted image (Admin only)"""
    if request.method != "POST":
        return HttpResponseForbidden("POST required")

    hosted = get_object_or_404(HostedImage, serial=serial)
    hosted.delete()

    return redirect("distribution:image-upload-page")