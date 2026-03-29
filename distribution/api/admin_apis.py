from django.db import IntegrityError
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
from rest_framework.permissions import IsAdminUser, IsAuthenticated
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
        'nodeUser': drf_serializers.CharField(max_length=500),  # This is the username, don't need the entire user obvi
    }
), description="Update an existing remote node, with host, username, and password.")
@extend_schema(methods=['DELETE'], request=None, description="Deletes the remote node at the given host. This also deletes all associated users and authors.")
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAdminUser])
def remote_node_detail_api(request, nodeName):
    nodeName = unquote(nodeName)
    if request.method == 'GET':
        node = get_object_or_404(RemoteNode, nodeName=nodeName)
        return Response(serialize(node), status=200)
    elif request.method == 'PUT':
        try:
            if request.data.get('password', None) != request.data.get('confirm_password', None):
                return Response({'error': 'Passwords do not match'}, status=400)
            node = get_object_or_404(RemoteNode, nodeName=nodeName)
            node.delete()   # Since save() just makes another row in the table and nodeName and host are unique, so we need to delete it to properly update it

            new_host = request.data.get('host')

            if new_host:
                node.host = new_host.rstrip('/').removesuffix('/api')
            if request.data.get('username', None):
                node.username = request.data.get('username', None)
            if request.data.get('password', None):
                node.password = request.data.get('password', None)
            nodeUserUsername = request.data.get('nodeUser', None)
            if nodeUserUsername:
                nodeUser = User.objects.filter(username=nodeUserUsername).first()
                if not nodeUser:
                    return Response({'error': f'No user exists with the username {nodeUserUsername}'}, status=404)
                node.nodeUser = nodeUser
            node.save(force_insert=True)
            return Response(serialize(node), status=200)
        except IntegrityError as e:
            print(str(e))
            return Response({'error': f'{str(e)}'}, status=400)
        except Exception as e:
            print(str(e))
            return Response({'error': str(e)}, status=500)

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
        'nodeUser': drf_serializers.CharField(max_length=500),  # Again, just the username
    }
), description="Add a new remote node, with host, username, password, and optionally a node user account for incoming requests from the foreign node.")
@api_view(['GET', 'POST'])
@permission_classes([IsAdminUser])
def remote_node_list_api(request):
    if request.method == 'GET':
        nodes = RemoteNode.objects.all()
        return Response(serialize(nodes, many=True), status=200)
    elif request.method == 'POST':
        if request.data['password'] != request.data['confirm_password']:
            return Response({'error': 'Passwords do not match'}, status=400)
        if RemoteNode.objects.filter(nodeName=request.data['nodeName']).exists():
            return Response({'error': 'Node name already exists'}, status=400)
        if RemoteNode.objects.filter(host=request.data['host']).exists():
            return Response({'error': 'Host already exists'}, status=400)
        nodeUserUsername = request.data.pop('nodeUser', None)
        serializer = RemoteNodeSerializer(data=request.data)
        if serializer.is_valid():
            if nodeUserUsername:
                nodeUser = User.objects.filter(username=nodeUserUsername).first()
                if not nodeUser:
                    return Response({'error': f'No user exists with the username {nodeUserUsername}'}, status=404)
                serializer.save(nodeUser=nodeUser)
                return Response(serializer.data, status=201)    # Since we don't wanna double save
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
@permission_classes([IsAdminUser])
def node_user_list_api(request):
    if request.method == 'GET':
        # Since we wanna show all Users that are possible remote users, we show all without authors
        # Since a user isn't created until someone signs up, we should never have a user without an author that isn't either an admin account or a remote node
        users = User.objects.filter(author__isnull=True)
        return Response(serialize(users, many=True), status=200)
    elif request.method == 'POST':

        if request.data['password'] != request.data['confirm_password']:
            return Response({'error': 'Passwords do not match'}, status=400)
        
        nodeName = request.data.get('nodeName')
        node = RemoteNode.objects.filter(nodeName=nodeName).first() if nodeName else None

        # Create the user and save it to the remote node
        new_user = User.objects.create_user(username=request.data['username'], password=request.data['password'])
        if node:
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
@permission_classes([IsAdminUser])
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
        
        return Response(serialize(user), status=200)
    elif request.method == 'DELETE':
        user.delete()
        return Response(status=204)
