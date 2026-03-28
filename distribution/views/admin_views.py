from django.http import Http404, HttpResponseForbidden, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Q
from django.contrib.contenttypes.models import ContentType
import requests, base64
from django.contrib.auth.models import User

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

@login_required(login_url='/login/')
@user_passes_test(lambda u: u.is_staff)
def admin_dash_view(request):
    nodes = RemoteNode.objects.all().select_related('nodeUser')
    orphan_users = User.objects.filter(author__isnull=True, remotenode__isnull=True, is_staff=False)
    return render(request, 'distribution/admin/admin_dash.html', {
        'nodes': nodes,
        'orphan_users': orphan_users,
    })

@login_required(login_url='/login/')
@user_passes_test(lambda u: u.is_staff)
def edit_remote_node_view(request, nodeName):
    return render(request, 'distribution/admin/node_update.html')

@login_required(login_url='/login/')
@user_passes_test(lambda u: u.is_staff)
def create_remote_node_view(request):
    return render(request, 'distribution/admin/node_creation.html')
