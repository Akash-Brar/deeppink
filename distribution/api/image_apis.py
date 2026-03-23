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

@extend_schema(methods=['GET'], responses=HostedImageSerializer(many=True), description="List all hosted images (Admin only).")
@extend_schema(methods=['POST'], request=HostedImageSerializer, responses={201: HostedImageSerializer}, description="Upload a new image to the server (Admin only).")
@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, FormParser])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def hosted_image_list_api(request):
    """GET: List all hosted images
       POST: Upload a new image to the server (Admin only)"""
    if not require_staff(request):
        return Response({"error": "Admin only"}, status=403)

    if request.method == "GET":
        qs = HostedImage.objects.order_by("-published")[:200]
        return Response(HostedImageSerializer(qs, many=True, context={"request": request}).data)

    author = get_object_or_404(Author, user=request.user)

    image_file = request.FILES.get("image")
    if not image_file:
        return Response({"image": ["This field is required."]}, status=400)

    alt = request.data.get("alt", "")
    content_type, encoded, error = encode_uploaded_image(image_file)
    if error:
        return Response({"image": [error]}, status=400)

    hosted = HostedImage.objects.create(
        uploader=author,
        contentType=content_type,
        content=encoded,
        alt=alt,
    )
    return Response(HostedImageSerializer(hosted, context={"request": request}).data, status=201)

@extend_schema(methods=['GET'], responses=HostedImageSerializer, description="Retrieve details of a specific hosted image (Admin only).")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete a specific hosted image (Admin only).")
@api_view(["GET", "DELETE"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def hosted_image_detail_api(request, serial):
    """GET: Retrieve details of a hosted image
       DELETE: Delete a hosted image (Admin only)"""
    if not require_staff(request):
        return Response({"error": "Admin only"}, status=403)

    hosted = get_object_or_404(HostedImage, serial=serial)

    if request.method == "GET":
        return Response(HostedImageSerializer(hosted, context={"request": request}).data)

    hosted.delete()
    return Response(status=204)

@extend_schema(
    methods=['GET'],
    responses={
        (200, 'image/png'): OpenApiTypes.BINARY,
        (200, 'image/jpeg'): OpenApiTypes.BINARY,
        500: OpenApiTypes.OBJECT,
    },
    description="Serve the raw image bytes for a hosted image.",
)
@api_view(["GET"])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def hosted_image_content_api(request, serial):
    """Serve the raw image content for a hosted image"""
    hosted = get_object_or_404(HostedImage, serial=serial)

    try:
        image_bytes = base64.b64decode(hosted.content)
    except Exception:
        return Response({"error": "Stored image is invalid."}, status=500)

    return HttpResponse(image_bytes, content_type=hosted.contentType)