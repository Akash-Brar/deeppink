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

@extend_schema(methods=['GET'], responses=NotificationSerializer(many=True), description="Get all notifications in the author's inbox.")
@extend_schema(
    methods=['POST'],
    responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    description="Send a Follow, Like, Post, or Comment to the inbox.",
)
@extend_schema(methods=['DELETE'], request=None, responses={204: None}, description="Clear the inbox.")
@api_view(['POST', 'GET', 'DELETE'])
def inbox_api(request, recipient_serial):
    """
    List all notifications of a recipient with GET or create a new Like/Follow/Comment/Entry notification and corresponding object.
    Also create a new Like/Follow/Comment/Entry alongside it's corresponding notification using POST.
    """
    
    class MissingFieldError(Exception):
        pass

    def pop_and_validate(data_dict, key):
        # Get to not destroy the object
        val = data_dict.get(key, None)
        if not val:
            raise MissingFieldError(f"Field *{key}* is required.")
        return val

    recipient = get_object_or_404(Author, serial=recipient_serial)

    if request.method == 'GET':
        if request.user != recipient.user:
            return Response({"error": "Permission denied"}, status=403)

        entry_type = ContentType.objects.get_for_model(Entry)
        notifications = Notification.objects.filter(recipient=recipient).exclude(content_type=entry_type).order_by('-timestamp')
        serializer = NotificationSerializer(notifications, many=True)

        return Response(serializer.data)

    elif request.method == 'POST':

        data = request.data.copy()

        try:
            content_type = pop_and_validate(data, 'type')
        except MissingFieldError as e:
            return Response({'error': str(e)}, status=400)

        content = None

        if content_type == 'follow':
            try:
                actor_data = pop_and_validate(data, 'actor')
            except MissingFieldError as e:
                return Response({'error': str(e)}, status=400)

            actor = get_author(request,
                fqid=actor_data['id'],
                author=actor_data
            )
            if not actor:
                return Response({'error': 'Could not resolve actor author.'}, status=400)

            existing = FollowRequest.objects.filter(actor=actor, object=recipient).first()
            if existing:
                # Already received this follow request so we return the existing notification
                existing_notif = Notification.objects.filter(
                    recipient=recipient,
                    content_type=ContentType.objects.get_for_model(FollowRequest),
                    object_id=existing.pk
                ).first()
                if existing_notif:
                    return Response(serialize(existing_notif), status=201)
                content = existing
            else:
                content_serializer = FollowRequestSerializer(data=data)
                if content_serializer.is_valid():
                    content = content_serializer.save(actor=actor, object=recipient)
                else:
                    return Response(content_serializer.errors, status=400)
        elif content_type == 'like':
            # Author, object, id, and published are all read only so we gotta save em seperately
            try:
                author_data = pop_and_validate(data, 'author')
                like_id = pop_and_validate(data, 'id')
                published = pop_and_validate(data, 'published')
                pop_and_validate(data, 'object')  # Ensure 'object' is present
            except MissingFieldError as e:
                return Response({'error': str(e)}, status=400)

            author = get_author(request,
                fqid=author_data['id'],
                author=author_data
            )

            existing_like = Like.objects.filter(id=like_id).first()
            if existing_like:
                content_serializer = LikeSerializer(existing_like, data=data, partial=True)
            else:
                content_serializer = LikeSerializer(data=data)
                
            if content_serializer.is_valid():
                content = content_serializer.save(author=author, id=like_id, published=published) 
                
                target_entry = like_target(content)
                if not target_entry or not can_author_view_entry(author, target_entry):
                    content.delete()
                    return Response({"error": "You do not have permission to like this"}, status=403)
            else:
                return Response(content_serializer.errors, status=400)
        elif content_type == 'entry':
            # All these things are read_only too so gotta do this shiza
            try:
                author_data = pop_and_validate(data, 'author')
                entry_id = pop_and_validate(data, 'id')
                published = pop_and_validate(data, 'published')
            except MissingFieldError as e:
                return Response({'error': str(e)}, status=400)

            author = get_author(request,
                fqid=author_data['id'],
                author=author_data
            )
            
            existing_entry = Entry.objects.filter(id=entry_id).first()
            if existing_entry:
                content_serializer = EntrySerializer(existing_entry, data=data, partial=True)
            else:
                content_serializer = EntrySerializer(data=data)
                
            if content_serializer.is_valid():
                content = content_serializer.save(author=author, id=entry_id, published=published)
            else:
                return Response(content_serializer.errors, status=400)
                
        elif content_type == 'comment':
            # Same here
            try:
                author_data = pop_and_validate(data, 'author')
                comment_id = pop_and_validate(data, 'id')
                published = pop_and_validate(data, 'published')
            except MissingFieldError as e:
                return Response({'error': str(e)}, status=400)

            author = get_author(request,
                fqid=author_data['id'],
                author=author_data
            )

            existing_comment = Comment.objects.filter(id=comment_id).first()
            if existing_comment:
                content_serializer = CommentSerializer(existing_comment, data=data, partial=True)
            else:
                content_serializer = CommentSerializer(data=data)
                
            if content_serializer.is_valid():
                entry = content_serializer.validated_data.get('entry')
                if not can_author_view_entry(author, entry):
                    return Response({"error": "You do not have permission to comment on this entry"}, status=403)
                
                content = content_serializer.save(author=author, id=comment_id, published=published)
            else:
                return Response(content_serializer.errors, status=400)

        else:
            return Response({'error': f"'{content_type}' is not a valid content type."}, status=400)

        if isinstance(content, Entry):
            InboxEntry.objects.update_or_create(
                recipient=recipient,
                entry=content,
            )
            return Response(serialize(content), status=201)

        # Otherwise they are local and need a notification
        notification = Notification.objects.create(
            recipient=recipient,
            content_type=ContentType.objects.get_for_model(content),
            object_id=content.pk
        )
        return Response(serialize(notification), status=201)

    # Not an option right now, but in the case of clearing our inbox later
    # Could also be changed to just mark them as read and not return them in the GET
    elif request.method == 'DELETE':
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)
        elif request.user != recipient.user:
            return Response({"error": "Permission denied"}, status=403)

        follow_type = ContentType.objects.get_for_model(FollowRequest)
        Notification.objects.filter(recipient=recipient).exclude(content_type=follow_type).delete()
        return Response(status=204)


@extend_schema(methods=['GET'], responses=NotificationSerializer, description="Get the details of a single notification.")
@api_view(['GET'])
def inbox_detail_api(request, recipient_serial, notification_serial):
    """Get the details of a single notification."""
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)

    author = get_object_or_404(Author, serial=recipient_serial)
    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)

    notification = get_object_or_404(Notification, recipient=author, serial=notification_serial)
    serializer = NotificationSerializer(notification)
    return Response(data=serializer.data)
