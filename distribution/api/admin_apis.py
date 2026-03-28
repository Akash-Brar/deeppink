from django.http import Http404, HttpResponseForbidden, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Q
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth.models import User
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
from ..classes.serializers import AuthorSerializer, AuthorProfileSerializer, EntrySerializer, CommentSerializer, LikeSerializer, FollowRequestSerializer, NotificationSerializer, HostedImageSerializer, RemoteNodeSerializer
from ..external_api import sync_github_activity
from ..helpers.utils import *
from urllib.parse import unquote

@extend_schema(methods=['GET'], responses=RemoteNodeSerializer(many=True), description="Gets a list of all the current known remote nodes with our username and password for them.")
@extend_schema(methods=['PUT'], request=inline_serializer(
    'RemoteNodeCreationForm',
    {
        'nodeName': drf_serializers.CharField(max_length=200),
        'host': drf_serializers.CharField(max_length=200),
        'username': drf_serializers.CharField(max_length=150),
        'password': drf_serializers.CharField(max_length=150),
        'confirm_password': drf_serializers.CharField(max_length=150),
    }
), description="Update an existing remote node, with host, username, and password.")
@extend_schema(methods=['DELETE'], request=None, description="Deletes the remote node at the given host. This also deletes all associated users and authors.")
@api_view(['GET', 'PUT', 'DELETE'])
@user_passes_test(lambda u: u.is_staff)
@login_required(login_url='/login')
def remote_node_detail_api(request, nodeName):
    nodeName = unquote(nodeName)
    if request.method == 'GET':
        node = get_object_or_404(RemoteNode, nodeName=nodeName)
        return Response(serialize(node))
    elif request.method == 'PUT':
        if request.data['password'] != request.data['confirm_password']:
            return Response({'error': 'Passwords do not match'}, status=400)
        node = get_object_or_404(RemoteNode, nodeName=nodeName)
        if request.data['host']:
            node.host = request.data['host']
        if request.data['username']:
            node.username = request.data['username']
        if request.data['password']:
            node.password = request.data['password']
        node.save()
        return Response(serialize(node))
    elif request.method == 'DELETE':
        node = get_object_or_404(RemoteNode, nodeName=nodeName)
        node.delete()
        return Response(status=204) 

@extend_schema(methods=['GET'], responses=RemoteNodeSerializer(many=True), description="Gets a list of all the current known remote nodes with our username and password for them.")
@extend_schema(methods=['POST'], request=inline_serializer(
    'RemoteNodeCreationForm',
    {
        'nodeName': drf_serializers.CharField(max_length=200),
        'host': drf_serializers.CharField(max_length=200),
        'username': drf_serializers.CharField(max_length=150),
        'password': drf_serializers.CharField(max_length=150),
        'confirm_password': drf_serializers.CharField(max_length=150),
    }
), description="Add a new remote node, with host, username, and password.")
@api_view(['GET', 'POST'])
@user_passes_test(lambda u: u.is_staff)
@login_required(login_url='/login')
def remote_node_list_api(request):
    if request.method == 'GET':
        nodes = RemoteNode.objects.all()
        return Response(serialize(nodes, many=True))
    elif request.method == 'POST':
        if request.data['password'] != request.data['confirm_password']:
            return Response({'error': 'Passwords do not match'}, status=400)
        if RemoteNode.objects.filter(nodeName=request.data['nodeName']).exists():
            return Response({'error': 'Node name already exists'}, status=400)
        if RemoteNode.objects.filter(host=request.data['host']).exists():
            return Response({'error': 'Host already exists'}, status=400)
        serializer = RemoteNodeSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

@extend_schema(methods=['GET'], responses=inline_serializer(    
    'UserListSerializer',
    {
        'username': drf_serializers.CharField(max_length=150),
        'password': drf_serializers.CharField(max_length=150),
        'confirm_password': drf_serializers.CharField(max_length=150),
        'nodeName': drf_serializers.CharField(max_length=200),
    }
, many=True), description="Gets a list of all the current local users.")
@extend_schema(methods=['POST'], request=inline_serializer(
    'NodeUserRegistrationForm',
    {
        'username': drf_serializers.CharField(max_length=150),
        'password': drf_serializers.CharField(max_length=150),
        'confirm_password': drf_serializers.CharField(max_length=150),
        'nodeName': drf_serializers.CharField(max_length=200),
    }
), description="Add a new remote node user account.")
@api_view(['GET', 'POST'])
@user_passes_test(lambda u: u.is_staff)
@login_required(login_url='/login')
def node_user_list_api(request):
    if request.method == 'GET':
        users = User.objects.all()
        return Response(serialize(users, many=True))
    elif request.method == 'POST':

        if request.data['password'] != request.data['confirm_password']:
            return Response({'error': 'Passwords do not match'}, status=400)
        
        node = get_object_or_404(RemoteNode, nodeName=request.data['nodeName'])

        # Create the user and save it to the remote node
        new_user = User.objects.create_user(username=request.data['username'], password=request.data['password'])
        node.nodeUser = new_user
        node.save()
        
        return Response(serialize(new_user), status=201)

@extend_schema(methods=['PUT'], request=inline_serializer(
    'NodeUserUpdateForm',
    {
        'username': drf_serializers.CharField(max_length=150),
        'password': drf_serializers.CharField(max_length=150),
    }
), description="Update an existing remote node user account.")
@extend_schema(methods=['DELETE'], request=None, description="Deletes the remote node user account.")
@api_view(['PUT', 'DELETE'])
@user_passes_test(lambda u: u.is_staff)
@login_required(login_url='/login')
def node_user_detail_api(request, username):
    user = get_object_or_404(User, username=username)
    if request.method == 'PUT':
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        password = data.pop('password', None)
        new_username = data.pop('username', None)

        if not password:
            return Response({'error': 'Password is required'}, status=400)

        user.set_password(password)
        if new_username:
            user.username = new_username
        user.save()
        
        return Response(serialize(user), status=201)
    elif request.method == 'DELETE':
        user.delete()
        return Response(status=204)
