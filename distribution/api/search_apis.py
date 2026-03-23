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

# for user search
@extend_schema(methods=['GET'], responses=OpenApiTypes.OBJECT, description="Search for authors by displayName or github. Returns JSON for the Live Search dropdown.")
@api_view(['GET'])
@authentication_classes([SessionAuthentication, BasicAuthentication])
@permission_classes([IsAuthenticated])
def search_users(request):
    """
    Search for authors by displayName or github
    Returns JSON for the Live Search dropdown
    """
    query = request.query_params.get('q', '').strip()
    
    if not query:
        return Response({'results': []})

    # get_authors uses thefuzz which does Levensthein or something like that to score similarity
    # It also seeds all known nodes using a threadpool to distribute the load and never take longer than 1 second for all fetches
    # It then grabs item_count number of random authors from the author list
    # This allows us to start getting cross-referenced with other nodes without needing to manually pull anything
    # It can be intensive, so USE A DEBOUNCE PLEASE (I'm gonna implement that for the searching rn, but if you are going to use this later please use a debounce)
    authors = get_authors(request, 15, query)    # It still references all our local authors tho!

    data = [
        {
            'displayName': author.displayName,
            'serial': str(author.serial),
        } for author in authors
    ]
    
    return Response({'results': data})