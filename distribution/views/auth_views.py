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

# If the user clicks "Submit" on the form
def signup_view(request):
    
    if request.method == 'POST':
        form = AuthorRegistrationForm(request.POST)
        
        if form.is_valid():
            user = form.save(commit=False)
            
            user.is_active = False 
            user.save() 
            
            display_name = form.cleaned_data.get('displayName')
            github_url = form.cleaned_data.get('github')
            
            current_host = f"{request.scheme}://{request.get_host()}/api/"
            author = Author(
                user=user,
                displayName=display_name,
                github=github_url,
                host=current_host
            )
            author.save(web_root=request.build_absolute_uri('/'))
            
            return redirect('distribution:pending_approval')
            
    # If they are just visiting the page for the first time (GET request)
    else:
        form = AuthorRegistrationForm()
        
    return render(request, 'distribution/signup.html', {'form': form})

# simple screen to show after signup, letting the user know their account is pending approval
def pending_approval_view(request):
    return render(request, 'distribution/pending-approval.html')