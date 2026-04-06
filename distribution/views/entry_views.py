

from django.http import Http404, HttpResponseForbidden, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db.models import Q
from django.contrib.contenttypes.models import ContentType
import requests, base64, imghdr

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

def entry_detail_page(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    # Apply visibility rules
    if not can_view_entry(request.user, entry):
        raise Http404("Entry not found.")

    if entry.contentType == "text/markdown":
        entry.rendered_content = commonmark(entry.content)
    else:
        entry.rendered_content = entry.content

    author_url = author.web
    author_id = author.id

    return render(request, "distribution/entry_detail.html", {
        "entry": entry,
        "share_url": entry.web,
        "author_url": author_url,
        "author_id": author_id
    })

@login_required(login_url='/login/')
def create_entry_view(request):
    # Get the current author
    current_author = get_object_or_404(Author, user=request.user)

    if request.method == 'POST':
        form = EntryForm(request.POST, request.FILES)   

        if form.is_valid():
            ctype = form.cleaned_data["contentType"]
            image = form.cleaned_data.get("image")

            # IMAGE POSTS
            if ctype == "image":

                if not image:
                    form.add_error("image", "Please upload an image.")
                    return render(request, "distribution/create_entry.html", {"form": form, "hosted_images": HostedImage.objects.order_by("-published")})

                # image size check again just in case
                if image.size > 2 * 1024 * 1024:
                    form.add_error("image", "Image too large (max 2 MB).")
                    return render(request, "distribution/create_entry.html", {"form": form, "hosted_images": HostedImage.objects.order_by("-published")})
                
                if image.content_type not in ["image/png", "image/jpeg"]:
                    form.add_error("image", "Only PNG or JPEG images are allowed.")
                    return render(request, "distribution/create_entry.html", {"form": form, "hosted_images": HostedImage.objects.order_by("-published")})
                
                # convert uploaded image to base64
                raw_bytes = image.read()
                b64 = base64.b64encode(raw_bytes).decode("utf-8")
                image_type = imghdr.what(None, h=raw_bytes)

                if image_type not in ["png", "jpeg"]:
                    form.add_error("image", "Only PNG or JPEG images are allowed.")
                    return render(request, "distribution/create_entry.html", {"form": form, "hosted_images": HostedImage.objects.order_by("-published")})
               
                if image_type == "png":
                    ctype = Entry.ContentType.PNG
                else:
                    ctype = Entry.ContentType.JPEG

                entry = Entry(
                    author=current_author,
                    title=form.cleaned_data["title"],
                    description=form.cleaned_data["description"],
                    content=b64,
                    contentType=ctype,
                    visibility=form.cleaned_data["visibility"],
                )
            else:
                # markdown or normal
                content = (form.cleaned_data.get("content") or "").strip()
                if not content:
                    form.add_error("content", "Content is required for non-image posts.")
                    return render(request, "distribution/create_entry.html", {"form": form, "hosted_images": HostedImage.objects.order_by("-published")})
                
                if form.cleaned_data.get("markdown"):
                    ctype = Entry.ContentType.MARKDOWN
                else:
                    ctype = Entry.ContentType.PLAIN

                entry = Entry(
                    author=current_author,
                    title=form.cleaned_data["title"],
                    description=form.cleaned_data["description"],
                    content=content,
                    contentType=ctype,
                    visibility=form.cleaned_data["visibility"],
                )
            entry.save()
            push_entry_to_followers(entry)
            return redirect("distribution:stream")
    else:
        form = EntryForm()

    return render(request, 'distribution/create_entry.html', {
        'form': form,
        'hosted_images': HostedImage.objects.order_by("-published")
    })

def entry_detail_view(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    # Deleted entries - nobody can see
    if entry.visibility == Entry.Visibility.DELETED:
        raise Http404

    if entry.visibility == Entry.Visibility.FRIENDS and not request.user.is_authenticated:
        return redirect('/login/')

    if not can_view_entry(request.user, entry):
        raise Http404

    if entry.contentType == "text/markdown":
        entry.rendered_content = commonmark(entry.content)
    else:
        entry.rendered_content = entry.content

    # PUBLIC and UNLISTED - anyone can see
    return render(request, 'distribution/entry_detail.html', {
        'entry': entry,
        'share_url': entry.web,
        'author_url': author.web,
    })


@login_required(login_url='/login/')
def my_entries_view(request):
    current_author = get_object_or_404(Author, user=request.user)

    # Show all entries except deleted
    entries = Entry.objects.filter(
        author=current_author
    ).exclude(
        visibility=Entry.Visibility.DELETED
    ).order_by('-published')

    for entry in entries:
        if entry.contentType == "text/markdown":
            entry.rendered_content = commonmark(entry.content)
        else:
            entry.rendered_content = entry.content

    return render(request, 'distribution/my_entries.html', {
        'entries': entries,
        'current_author': current_author
    })

@login_required(login_url="/login/")
def edit_entry_view(request, author_serial, entry_serial):
    current_author = get_object_or_404(Author, user=request.user)
    entry = get_object_or_404(Entry, serial=entry_serial)

    if entry.author != current_author:
        return HttpResponseForbidden("Not allowed")
    if entry.visibility == Entry.Visibility.DELETED:
        return HttpResponseForbidden("Cannot edit a deleted entry")

    if request.method == "POST":
        form = EntryForm(request.POST, request.FILES)
        if form.is_valid():
            ctype = form.cleaned_data["contentType"]

            entry.title = form.cleaned_data["title"]
            entry.description = form.cleaned_data["description"]
            prev_visibility = entry.visibility
            entry.visibility = form.cleaned_data["visibility"]
            entry.contentType = ctype

            # An Image
            if ctype == "image":
                image = form.cleaned_data.get("image")

                # If they uploaded a new image, replace it
                if image:
                    if image.size > 2 * 1024 * 1024:
                        form.add_error("image", "Image too large (max 2MB).")
                        return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": HostedImage.objects.order_by("-published")})
                    
                    if image.content_type not in ["image/png", "image/jpeg"]:
                        form.add_error("image", "Only PNG or JPEG images are allowed.")
                        return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": HostedImage.objects.order_by("-published")})
                    
                    raw_bytes = image.read()
                    entry.content = base64.b64encode(raw_bytes).decode("utf-8")
                    image_type = imghdr.what(None, h=raw_bytes)

                    if image_type not in ["png", "jpeg"]:
                        form.add_error("image", "Only PNG or JPEG images are allowed.")
                        return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": HostedImage.objects.order_by("-published")})
                    if image_type == "png":
                        ctype = Entry.ContentType.PNG
                    else:
                        ctype = Entry.ContentType.JPEG
                # If they didn't upload a new one,
                # just keep the existing base64 content (do nothing)
            
            #Just text
            else:
                content = (form.cleaned_data.get("content") or "").strip()
                if not content:
                    form.add_error("content", "Content is required for non-image posts.")
                    return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": HostedImage.objects.order_by("-published")})
                entry.content = content

                if form.cleaned_data.get("markdown"):
                    entry.contentType = Entry.ContentType.MARKDOWN
                else:
                    entry.contentType = Entry.ContentType.PLAIN
                    
            entry.save()
            push_entry_to_followers(entry,prev_visibility)
            return redirect("distribution:stream")

    else:
        initial = {
            "title": entry.title,
            "description": entry.description,
            "visibility": entry.visibility,
            "contentType": entry.contentType,
        }
        # For image posts, don't prefill the textarea with base64
        
        if entry.contentType in [Entry.ContentType.PNG, Entry.ContentType.JPEG]:
            initial["content"] = ""
        else:
            initial["content"] = entry.content

        form = EntryForm(initial=initial)

    return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": HostedImage.objects.order_by("-published")})

@login_required(login_url="/login/")
def delete_entry_view(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    if request.user != author.user:
        return HttpResponseForbidden("Not allowed")

    previous_visibility = entry.visibility
    entry.visibility = Entry.Visibility.DELETED
    entry.save()
    push_entry_to_followers(entry, previous_visibility)

    return redirect('distribution:my-entries')