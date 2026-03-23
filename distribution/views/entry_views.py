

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

def entry_detail_page(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    # Apply visibility rules
    if not can_view_entry(request.user, entry):
        return Http404("Entry not found.")

    rendered_content = entry.content
    if entry.contentType == "text/markdown":
        rendered_content = commonmark(entry.content)

    author_url = author.web
    author_id = author.id

    return render(request, "distribution/entry_detail.html", {
        "entry": entry,
        "share_url": entry.web,
        "rendered_content": rendered_content,
        "author_url": author_url,
        "author_id": author_id
    })



@login_required(login_url='/login/')
def create_entry_view(request):
    current_author = get_object_or_404(Author, user=request.user)
    hosted_images = HostedImage.objects.order_by("-published")

    if request.method == 'POST':
        form = EntryForm(request.POST, request.FILES)
        image_file = request.FILES.get("image")

        if form.is_valid():
            content = (form.cleaned_data.get("content") or "").strip()
            ctype = form.cleaned_data["contentType"]

            image_instance = None

            if ctype in [Entry.ContentType.PLAIN, Entry.ContentType.MARKDOWN]:
                if not content:
                    form.add_error(None, "You must provide some text for this content type.")
                    return render(request, 'distribution/create_entry.html', {'form': form, 'hosted_images': hosted_images})

            elif ctype in [Entry.ContentType.PNG, Entry.ContentType.JPEG]:
                if not image_file:
                    form.add_error(None, "You must upload an image for this content type.")
                    return render(request, 'distribution/create_entry.html', {'form': form, 'hosted_images': hosted_images})

                content_type = image_file.content_type
                encoded_image = base64.b64encode(image_file.read()).decode('utf-8')

                image_instance = HostedImage.objects.create(
                    uploader=current_author,
                    contentType=content_type,
                    content=encoded_image,
                    alt=form.cleaned_data.get("title", "")
                )
                content = "" 

            elif ctype == Entry.ContentType.HYBRID:
                if image_file:
                    content_type = image_file.content_type
                    encoded_image = base64.b64encode(image_file.read()).decode('utf-8')
                    image_instance = HostedImage.objects.create(
                        uploader=current_author,
                        contentType=content_type,
                        content=encoded_image,
                        alt=form.cleaned_data.get("title", "")
                    )
                if not content and not image_instance:
                    form.add_error(None, "You must provide text or an image for a hybrid post.")
                    return render(request, 'distribution/create_entry.html', {'form': form, 'hosted_images': hosted_images})

            else:
                form.add_error(None, "Invalid content type.")
                return render(request, 'distribution/create_entry.html', {'form': form, 'hosted_images': hosted_images})

            entry = Entry.objects.create(
                author=current_author,
                title=form.cleaned_data["title"],
                description=form.cleaned_data["description"],
                content=content,
                contentType=ctype,
                visibility=form.cleaned_data["visibility"],
            )

            if image_instance:
                entry.image = image_instance
                entry.save()

            if entry:
                push_entry_to_followers(entry)
            return redirect("distribution:stream")

    else:
        form = EntryForm()

    return render(request, 'distribution/create_entry.html', {'form': form, 'hosted_images': hosted_images})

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

    rendered_content = entry.content
    if entry.contentType == "text/markdown":
        rendered_content = commonmark(entry.content)

    # PUBLIC and UNLISTED - anyone can see
    return render(request, 'distribution/entry_detail.html', {
        'entry': entry,
        'rendered_content': rendered_content,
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

    hosted_images = HostedImage.objects.order_by("-published")

    if request.method == "POST":
        form = EntryForm(request.POST, request.FILES)
        new_image_file = request.FILES.get("image")

        if form.is_valid():
            prev_visibility = entry.visibility
            entry.title = form.cleaned_data["title"]
            entry.description = form.cleaned_data["description"]
            entry.visibility = form.cleaned_data["visibility"]

            new_type = form.cleaned_data["contentType"]
            content = (form.cleaned_data.get("content") or "").strip()
            image_instance = entry.image 

            if new_type in [Entry.ContentType.PLAIN, Entry.ContentType.MARKDOWN]:
                entry.content = content
                entry.image = None
                if not content:
                    form.add_error(None, "You must provide some text for this content type.")
                    return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": hosted_images})

            elif new_type in [Entry.ContentType.PNG, Entry.ContentType.JPEG]:
                entry.content = "" 
                if new_image_file:
                    content_type = new_image_file.content_type
                    encoded_image = base64.b64encode(new_image_file.read()).decode('utf-8')
                    image_instance = HostedImage.objects.create(
                        uploader=current_author,
                        contentType=content_type,
                        content=encoded_image,
                        alt=form.cleaned_data.get("title", "")
                    )
                    entry.image = image_instance
                if not entry.image:
                    form.add_error(None, "You must upload an image for this content type.")
                    return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": hosted_images})

            elif new_type == Entry.ContentType.HYBRID:
                if new_image_file:
                    content_type = new_image_file.content_type
                    encoded_image = base64.b64encode(new_image_file.read()).decode('utf-8')
                    image_instance = HostedImage.objects.create(
                        uploader=current_author,
                        contentType=content_type,
                        content=encoded_image,
                        alt=form.cleaned_data.get("title", "")
                    )
                    entry.image = image_instance
                entry.content = content
                if not entry.content and not entry.image:
                    form.add_error(None, "You must provide text or an image for a hybrid post.")
                    return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": hosted_images})
            else:
                form.add_error(None, "Invalid content type.")
                return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": hosted_images})

            entry.contentType = new_type
            entry.save()
            if entry:
                push_entry_to_followers(entry, prev_visibility)
            return redirect("distribution:entry-detail", author_serial=entry.author.serial, entry_serial=entry.serial)

    else:
        initial = {
            "title": entry.title,
            "description": entry.description,
            "visibility": entry.visibility,
            "contentType": entry.contentType,
            "content": entry.content if entry.contentType in [Entry.ContentType.MARKDOWN, Entry.ContentType.PLAIN, Entry.ContentType.HYBRID] else "",
        }
        form = EntryForm(initial=initial)

    return render(request, "distribution/edit_entry.html", {"form": form, "entry": entry, "hosted_images": hosted_images})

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