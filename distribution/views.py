
# This file contains the logic for processing web requests and returning responses.

from django.http import Http404,HttpResponseForbidden, HttpResponse
from django.shortcuts import render, redirect
from .forms import AuthorRegistrationForm
from .models import RemoteNode, Author, Entry, Comment, Like, FollowRequest, Notification, HostedImage, InboxEntry
from django.contrib.auth.decorators import login_required, user_passes_test
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from drf_spectacular.utils import extend_schema, inline_serializer #this is so swagger can understand the serializers
from drf_spectacular.types import OpenApiTypes
from rest_framework.permissions import IsAuthenticated
from rest_framework import serializers as drf_serializers
from .serializers import AuthorSerializer, AuthorProfileSerializer, EntrySerializer, CommentSerializer, LikeSerializer, FollowRequestSerializer, NotificationSerializer, HostedImageSerializer
from django.shortcuts import get_object_or_404
from .external_api import sync_github_activity
import requests,base64
from django.db.models import Q
from .forms import AuthorRegistrationForm, EntryForm
from django.http import Http404
from commonmark import commonmark
from django.contrib import messages
from django.db.models import Q
from .forms import AuthorRegistrationForm, EntryForm
from django.contrib.contenttypes.models import ContentType

from .utils import serialize, serializer, send, friends, status, push_entry_to_followers, following, can_view_entry, can_view_like, like_target
from urllib.parse import unquote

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
            
            current_host = f"{request.scheme}://{request.get_host()}/"
            Author.objects.create(
                user=user,
                displayName=display_name,
                github=github_url,
                host=current_host
            )
            
            return redirect('distribution:pending_approval')
            
    # If they are just visiting the page for the first time (GET request)
    else:
        form = AuthorRegistrationForm()
        
    return render(request, 'distribution/signup.html', {'form': form})

# simple screen to show after signup, letting the user know their account is pending approval
def pending_approval_view(request):
    return render(request, 'distribution/pending-approval.html')


def profile_view(request, serial):
    """
    This renders the public html profile page for a specific author. It will also include their public entries.
    """

    profile_author = get_object_or_404(Author, serial=serial)

    sync_github_activity(profile_author) # fetch latest github activity for this author and save as entries before rendering profile

    public_entries = Entry.objects.filter(author=profile_author, visibility=Entry.Visibility.PUBLIC).order_by("-published")

    is_owner = request.user.is_authenticated and profile_author.user == request.user

    for entry in public_entries:
        if entry.contentType == "text/markdown":
            entry.rendered_content = commonmark(entry.content)
        else:
            entry.rendered_content = entry.content

    context = {
        "profile_author": profile_author,
        "entries": public_entries,
        "is_owner": is_owner,
        "status": status(request.user.author, profile_author) if request.user.is_authenticated else None,
    }

    return render(request, 'distribution/profile.html', context)


#This decorator ensures that only logged in users can access the home page. If a user tries to access it without being logged in, they will be redirected to the login page.
@login_required(login_url='/login/')
def home_page(request):
    return render(request, 'distribution/home_page.html')

@login_required(login_url='/login/')
def profile_edit_view(request, serial):
    author = get_object_or_404(Author, serial=serial)

    if request.user != author.user:
        return redirect("distribution:profile", serial=serial)

    if request.method == "POST":
        author.displayName = request.POST.get("displayName", author.displayName).strip()
        author.description = request.POST.get("description", author.description)

        old_github = author.github
        new_github = request.POST.get("github", "").strip()
        if new_github == "":
            author.github = None

        if old_github != new_github:
            # Deleting all entries by this author that have a github_id
            Entry.objects.filter(author=author, github_id__isnull=False).delete()
            author.github = new_github

        if "profileImage" in request.FILES:
            author.profileImage = request.FILES["profileImage"]

        author.save()
        return redirect("distribution:profile", serial=serial)
    
    return redirect("distribution:profile", serial=serial)

def entry_detail_page(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    # Apply visibility rules
    if entry.visibility == Entry.Visibility.DELETED:
        raise Http404("Entry not found")

    if entry.visibility == Entry.Visibility.FRIENDS:
        if not request.user.is_authenticated:
            raise Http404("Entry not found")

        # Check if requesting user is a friend
        request_author = request.user.author
        if request_author != author and not friends(author, request_author):
            raise Http404("Entry not found")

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

@extend_schema(methods=['GET'], responses=AuthorSerializer(many=True), description="List all authors on this node.")
@extend_schema(methods=['POST'], request=AuthorSerializer, responses={201: AuthorSerializer}, description="Create a new author profile.")
@api_view(['GET', 'POST'])
def author_list_api(request):
    """List all authors or create a new author"""
    if request.method == 'GET':

        try:
            page_number = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('size', 10))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"}, status=400)

        # 0-indexed start and end from 1-indexed param
        start = (page_number - 1) * page_size
        end = start + page_size  # Exclusive

        authors = Author.objects.all()[start:end]
        

        return Response({
            'type': 'authors',
            'authors':serialize(authors, many=True)
        })
    
    elif request.method == 'POST':
        serializer = AuthorSerializer(data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save(host=f"{request.scheme}://{request.get_host()}/")
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)



@extend_schema(methods=['GET'], responses=AuthorSerializer, description="Retrieve a specific author's profile.")
@extend_schema(methods=['PUT'], request=AuthorSerializer, responses=AuthorSerializer, description="Update an author's profile.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete an author.")
@api_view(['GET', 'PUT', 'DELETE'])
@parser_classes([MultiPartParser, FormParser])
def author_detail_api(request, serial):
    """Retrieve, update or delete an author"""
    author = get_object_or_404(Author, serial=serial)
    serializer = AuthorSerializer(author, context={"request": request})
    
    if request.method == 'GET':
        serializer = AuthorSerializer(author)
        return Response(serializer.data)
    
    # Check if user is authenticated and owns this author
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    
    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)
    
    elif request.method == 'PUT':
        serializer = AuthorSerializer(author, data=request.data, partial=True, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    
    elif request.method == 'DELETE':
        # Soft delete - deactivate user instead
        author.user.is_active = False
        author.user.save()
        return Response(status=204)
    


@extend_schema(methods=['GET'], responses=EntrySerializer(many=True), description="Get a list of public entries (paginated).")
@extend_schema(methods=['POST'], request=EntrySerializer, responses={201: EntrySerializer}, description="Create a new entry.")
@api_view(['GET', 'POST'])
def entry_list_api(request):
    """List all entries or create a new entry"""
    if request.method == 'GET':
        # basic pagination via query params: ?page=1&size=10
        try:
            page = int(request.query_params.get('page', 1))
            size = int(request.query_params.get('size', 10))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"}, status=400)
        if size < 1: size = 10

        qs = Entry.objects.exclude(visibility='DELETED').order_by('-published')

        # Only public entries for the global list is a safe default
        qs = qs.filter(visibility='PUBLIC')

        count = qs.count()
        start = (page - 1) * size
        end = start + size
        page_qs = qs[start:end]

        src = EntrySerializer(
            page_qs,
            many=True,
            context={
                "request": request,
                "include_comment_src": True,  #
                "include_like_src": True,
            }
        ).data

        return Response({
            "type": "entries",
            "page_number": page,
            "size": size,
            "count": count,
            "src": src,
        })

    # Handle POST create entry
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)

    serializer = EntrySerializer(data=request.data, context={"request": request})
    if serializer.is_valid():
        author = get_object_or_404(Author, user=request.user)
        serializer.save(author=author)
        return Response(serializer.data, status=201)
    return Response(serializer.errors, status=400)

@extend_schema(methods=['GET'], responses={200:None, 204:None, 404:None}, description="Check if an author has already liked a post. 200=No, 204=Yes, 404=No Entry")
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def entry_like_check_api(request, author_serial, entry_serial, actor_serial):
    author = request.user.author
    entry = get_object_or_404(Entry, serial=entry_serial)

    doesLikeExist = Like.objects.filter(object_url=entry.id, author=author).exists()

    return Response(status=204 if doesLikeExist else 200)


@extend_schema(methods=['GET'], responses=EntrySerializer, description="Retrieve a specific entry.")
@extend_schema(methods=['PUT'], request=EntrySerializer, responses=EntrySerializer, description="Update an existing entry.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete an entry.")
@api_view(['GET', 'PUT', 'DELETE'])
def entry_detail_api(request, serial):
    """Retrieve, update or delete an entry"""
    entry = get_object_or_404(Entry, serial=serial)
    
    if request.method == 'GET':
        # Check if user can see this entry
        if entry.visibility == 'PUBLIC':
            serializer = EntrySerializer(entry)
            return Response(serializer.data)
        elif entry.visibility == 'UNLISTED':
            # Anyone with the link can see unlisted
            serializer = EntrySerializer(entry)
            return Response(serializer.data)
        elif entry.visibility == 'FRIENDS':
            # Check if authenticated and are friends
            if not request.user.is_authenticated:
                return Response({"error": "Authentication required for friends-only content"}, status=401)
            if not friends(entry.author, request.user.author):
                return Response({"error": "Friends only"}, status=403)
            serializer = EntrySerializer(entry)
            return Response(serializer.data)
        else:  # DELETED
            return Response({"error": "Entry not found"}, status=404)
    
    # PUT/DELETE require authentication and ownership
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    
    if request.user != entry.author.user:
        return Response({"error": "Permission denied"}, status=403)
    
    if request.method == 'PUT':
        serializer = EntrySerializer(entry, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    
    elif request.method == 'DELETE':
        # Soft delete - mark as deleted
        entry.visibility = 'DELETED'
        entry.save()
        return Response(status=204)

@extend_schema(methods=['GET'], responses=NotificationSerializer(many=True), description="Get all notifications in the author's inbox.")
@extend_schema(
    methods=['POST'],
    responses={201: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    description="Send a Follow, Like, Post, or Comment to the inbox.",
)
@extend_schema(methods=['DELETE'], request=None, responses={204: None}, description="Clear the inbox.")
@api_view(['POST', 'GET', 'DELETE'])
@permission_classes([IsAuthenticated])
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

        # If there is not author or actor in the payload,
        # it has to be our frontend
        # This is not to be used anymore
        if 'author' not in data and 'actor' not in data:

            author = request.user.author

            if content_type == 'follow':
                if recipient in author.following.all():
                    return Response({'error': 'You are already following this person.'}, status=409)
                
                if FollowRequest.objects.filter(actor=author, object=recipient).exists():
                    return Response({'error': 'You have already requested to follow this individual.'}, status=409)

                content = FollowRequest.objects.create(
                    actor=author,
                    object=recipient,
                    summary=f"{author.displayName} wants to follow {recipient.displayName}.",
                    status='pending'
                )

            elif content_type == 'like':
                try:
                    object_url = pop_and_validate(data, 'object_url')
                except MissingFieldError as e:
                    return Response({'error': str(e)}, status=400)

                # Stop duplicate likes
                likeExists = Like.objects.filter(author=author, object_url=object_url).exists()
                if likeExists: return Response(status=409)

                content = Like.objects.create(
                    author = author,
                    object_url=object_url
                )

            elif content_type == 'comment':
                try:
                    entry = Entry.objects.filter(id=pop_and_validate(data, 'object_url'))
                    comment = pop_and_validate(data, 'summary')
                except MissingFieldError as e:
                    return Response({'error': str(e)}, status=400)
                
                if not entry.exists():
                    return Response({'Entry not found'}, status=400)

                entry = entry.first()

                content = Comment.objects.create(
                    author=author,
                    entry=entry,
                    comment=comment
                )

            else:
                return Response({'error': f"'{content_type}' is not a valid content type."}, status=400)

        else:

            if content_type == 'follow':
                try:
                    actor_data = pop_and_validate(data, 'actor')
                except MissingFieldError as e:
                    return Response({'error': str(e)}, status=400)

                actor, _ = Author.objects.update_or_create(
                    id=actor_data['id'],
                    defaults={
                        'displayName': actor_data.get('displayName', ''),
                        'host': actor_data.get('host', ''),
                        'github': actor_data.get('github'),
                        'profileImage': actor_data.get('profileImage'),
                        'web': actor_data.get('web')
                    },
                    create_defaults={
                        'remote': True  # If a user is created here then they are remote but don't wanna update all users to remote just in case
                    }
                )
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
                except MissingFieldError as e:
                    return Response({'error': str(e)}, status=400)

                author, _ = Author.objects.update_or_create(
                    id=author_data['id'],
                    defaults={
                        'displayName': author_data.get('displayName', ''),
                        'host': author_data.get('host', ''),
                        'github': author_data.get('github'),
                        'profileImage': author_data.get('profileImage'),
                        'web': author_data.get('web')
                    },
                    create_defaults={
                        'remote': True  # If a user is created here then they are remote but don't wanna update all users to remote just in case
                    }
                )

                content_serializer = LikeSerializer(data=data)
                if content_serializer.is_valid():
                    content = content_serializer.save(author=author, id=like_id, published=published) 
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

                author, _ = Author.objects.update_or_create(
                    id=author_data['id'],
                    defaults={
                        'displayName': author_data.get('displayName', ''),
                        'host': author_data.get('host', ''),
                        'github': author_data.get('github'),
                        'profileImage': author_data.get('profileImage'),
                        'web': author_data.get('web')
                    },
                    create_defaults={
                        'remote': True  # If a user is created here then they are remote but don't wanna update all users to remote just in case
                    }
                )
                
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

                author, _ = Author.objects.update_or_create(
                    id=author_data['id'],
                    defaults={
                        'displayName': author_data.get('displayName', ''),
                        'host': author_data.get('host', ''),
                        'github': author_data.get('github'),
                        'profileImage': author_data.get('profileImage'),
                        'web': author_data.get('web')
                    },
                    create_defaults={
                        'remote': True  # If a user is created here then they are remote but don't wanna update all users to remote just in case
                    }
                )

                content_serializer = CommentSerializer(data=data)
                if content_serializer.is_valid():
                    content = content_serializer.save(author=author, id=comment_id, published=published)
                else:
                    return Response(content_serializer.errors, status=400)

            else:
                return Response({'error': f"'{content_type}' is not a valid content type."}, status=400)

        # Send the post to remote if they are a remote user
        if recipient.remote:
            target_url = f"{recipient.id.rstrip('/')}/inbox"
            succ_sent = send(recipient.host, target_url, serialize(content))
            if not succ_sent: print("Message not successfully sent.")
            return Response(serialize(content), status=201)

        if isinstance(content, Entry):
            InboxEntry.objects.update_or_create(
                recipient=recipient,
                entry=content,
            )
            return Response(serialize(content), status=201)

        # Otherwise they are local and need a notification
        notification = Notification.objects.create(
            recipient=recipient,
            content=content
        )
        return Response(serialize(notification), status=201)

    # Not an option right now, but in the case of clearing our inbox later
    # Could also be changed to just mark them as read and not return them in the GET
    elif request.method == 'DELETE':
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)
        elif request.user != recipient.user:
            return Response({"error": "Permission denied"}, status=403)

        Notification.objects.filter(recipient=recipient).delete()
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

@login_required(login_url='/login/')
def inbox_view(request):

    author = Author.objects.get(user=request.user)
    entry_type = ContentType.objects.get_for_model(Entry)
    notifications = Notification.objects.filter(recipient=request.user.author).exclude(content_type=entry_type).order_by('-timestamp')

    return render(request, 'distribution/inbox.html', {
        'notifications': notifications,
        'author':author
        })    


@extend_schema(methods=['GET'], responses=AuthorProfileSerializer, description="Get a list of all followers for this author.")
@api_view(["GET"])
def follower_list_api(request, author_serial):
    """
    GET: Get a list of all followers of this author
    """

    author = get_object_or_404(Author, serial=author_serial)

    serializer = AuthorProfileSerializer(author)

    # Comes serialized to data
    followers = serializer.data.get('followers', [])

    return Response({
        'type':'followers',
        'followers': followers
    }, status=200)

@extend_schema(methods=['GET'], responses=AuthorSerializer, description="Check if a specific foreign author is a follower.")
@extend_schema(methods=['PUT'], request=None, responses={200: None}, description="Accept a foreign author as a follower.")
@extend_schema(methods=['DELETE'], request=None, responses={200: None}, description="Remove a foreign author as a follower.")
@api_view(["GET", "PUT", "DELETE"])
def follow_response_api(request, author_serial, foreign_author_fqid):
    """
    GET: Check if the foreign author is a follower of the author
    PUT: Accept a foreign author as a follower
    DELETE: Deny foreign author as a follower
    """

    author = get_object_or_404(Author, serial=author_serial)

    foreign_author = get_object_or_404(Author, id=unquote(foreign_author_fqid))

    if request.method=='GET':
        if foreign_author in author.followers.all():
            foreign_serializer = AuthorSerializer(foreign_author)
            return Response(data=foreign_serializer.data, status=200)
        else:
            return Response({'errors':f'{foreign_author.displayName} is not a follower of {author.displayName}'}, status=404)

    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    elif request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)

    if request.method=='PUT':

        pending_requests = FollowRequest.objects.filter(actor=foreign_author, object=author)

        if not pending_requests.exists():
            return Response({"error": "No pending follow request found"}, status=404)

        author.followers.add(foreign_author)

        pending_ids = list(pending_requests.values_list('id', flat=True))
        pending_requests.delete()

        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(FollowRequest)
        Notification.objects.filter(recipient=author, content_type=ct, object_id__in=pending_ids).delete()

        return Response(status=200)
    
    if request.method=='DELETE':
        pending_requests = FollowRequest.objects.filter(actor=foreign_author, object=author)
        if pending_requests.exists():
            pending_ids = list(pending_requests.values_list('id', flat=True))
            pending_requests.delete()
            
            from django.contrib.contenttypes.models import ContentType
            ct = ContentType.objects.get_for_model(FollowRequest)
            Notification.objects.filter(recipient=author, content_type=ct, object_id__in=pending_ids).delete()
            return Response(status=200)

        if foreign_author in author.followers.all():
            author.followers.remove(foreign_author)
            return Response(status=200)
        else:
            return Response({'errors':f'{foreign_author.displayName} is not a follower of {author.displayName}'}, status=404)

@extend_schema(methods=['GET'], responses=AuthorSerializer(many=True), description="Get a list of all the users this author follows.")
@api_view(['GET'])
def following_list_api(request, author_serial):
    """
    GET: Get a list of all the users this user follows
    """
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)

    author = get_object_or_404(Author, serial=author_serial)
    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)

    following_authors = author.following.all()
    serializer = AuthorSerializer(following_authors, many=True)
    return Response({
        'type':'following',
        'items': serializer.data
    }, status=200)

@extend_schema(methods=['GET'], responses=AuthorSerializer, description="Check if author_serial is following foreign_author.")
@extend_schema(methods=['PUT'], request=None, responses={200: None, 201: None}, description="Generates a follow request to foreign_author.")
@extend_schema(methods=['DELETE'], request=None, responses={204: None}, description="Unfollows foreign_author.")
@api_view(["GET", "PUT", "DELETE"])
def following_api(request, author_serial, foreign_author_fqid):
    """
    GET: Check if author_serial is following foreign_author
    PUT: Generates a follow request to foreign_author
    DELETE: Unfollows foreign_author
    """

    author = get_object_or_404(Author, serial=author_serial)
    foreign_author = get_object_or_404(Author, id=foreign_author_fqid)

    if request.method == 'GET':
        if foreign_author in author.following.all():
            return Response(AuthorSerializer(foreign_author).data, status=200)
        else:
            return Response({'error': 'Not following'}, status=404)
            
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    elif request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)
        
    if request.method == 'PUT':
        if foreign_author in author.following.all():
            return Response({'error':'You are already following this author.'}, status=409)
        
        follow_request, created = FollowRequest.objects.get_or_create(
            actor=author,
            object=foreign_author,
            defaults={'summary': f"{author.displayName} wants to follow {foreign_author.displayName}"}
        )
        
        # Send to remote node if foreign author is remote
        if foreign_author.remote:
            from .utils import send, serialize
            target_url = f"{foreign_author.id.rstrip('/')}/inbox"
            send(foreign_author.host, target_url, serialize(follow_request))
        else:
            Notification.objects.create(recipient=foreign_author, content=follow_request)
            
        return Response(status=201 if created else 200)
        
    if request.method == 'DELETE':
        if foreign_author in author.following.all():
            author.following.remove(foreign_author)
            return Response(status=204)
        else:
            return Response({'error': 'Not following'}, status=404)

@extend_schema(methods=['GET'], responses=FollowRequestSerializer(many=True), description="Get a list of follow requests for this author.")
@api_view(["GET"])
def follow_request_list_api(request, author_serial):
    """
    GET: Used by AUTHOR_SERIAL to check who wants to follow them through the API
    """
    author = get_object_or_404(Author, serial=author_serial)
    
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)
        
    requests = FollowRequest.objects.filter(object=author)
    serializer = FollowRequestSerializer(requests, many=True)
    return Response({
        "type": "follow_requests",
        "items": serializer.data
    }, status=200)

@extend_schema(methods=['DELETE'], responses={204: None, 404: None}, description="Cancel an outgoing follow request that you sent to foreign_author.")
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def outbound_follow_request_api(request, author_serial, foreign_author_fqid):
    """
    DELETE: Cancel an outgoing pending follow request that author sent to foreign_author.
    """
    author = get_object_or_404(Author, serial=author_serial)

    if request.user != author.user:
        return Response({"error": "Permission denied"}, status=403)

    foreign_author = get_object_or_404(Author, id=foreign_author_fqid)
    fol_req = FollowRequest.objects.filter(actor=author, object=foreign_author)
    if not fol_req.exists():
        return Response({"error": "No pending follow request found."}, status=404)

    type = ContentType.objects.get_for_model(FollowRequest)
    deleted_count, _ = Notification.objects.filter(content_type=type, object_id=fol_req.first().id).delete()

    deleted_count, _ = fol_req.delete()
    return Response(status=204)


@extend_schema(methods=['GET'], responses=EntrySerializer(many=True), description="Get the recent entries paginated for the provided author.")
@extend_schema(methods=['POST'], request=EntrySerializer, responses={201: EntrySerializer}, description="Create a new entry for the author.")
@api_view(["POST", "GET"])
def create_entry(request,author_serial):
    """
    POST: Create a new entry for the author
    GET: Get the recent entries paginated for the provided author. Only those visible to the requester based on their relation to the author.
    """  

    author = get_object_or_404(Author,serial=author_serial)

    if request.method == 'GET':
        try:
            page_number = int(request.query_params.get('page', 1))
            page_size = int(request.query_params.get('size', 10))
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"}, status=400)

        start = (page_number - 1) * page_size
        end = start + page_size

        request_author = None
        if request.user.is_authenticated and hasattr(request.user, "author"):
            request_author = request.user.author

        if request_author == author:
            allowed_vis = [
                Entry.Visibility.PUBLIC,
                Entry.Visibility.UNLISTED,
                Entry.Visibility.FRIENDS,
            ]
        else:
            allowed_vis = [Entry.Visibility.PUBLIC]

            if request_author and following(request_author, author):
                allowed_vis.append(Entry.Visibility.UNLISTED)

            if request_author and friends(author, request_author):
                allowed_vis.append(Entry.Visibility.FRIENDS)

        entries = Entry.objects.filter(author=author, visibility__in=allowed_vis).order_by('-published')[start:end]

        if not entries:
            return Response({'errors': f'No entries on page {page_number}'}, status=404)

        return Response(serialize(entries, many=True), status=200)

    if request.method == 'POST':
        if not request.user.is_authenticated:
            return Response({"detail": "Authentication required"}, status=401)

        current = get_object_or_404(Author, user=request.user)
        if current != author:
            return Response({"detail": "Not Allowed"}, status=403)
        
        title = request.data.get("title")
        content = request.data.get("content")
        if not title or not content:
            return Response({"detail": "title and content are required"}, status=400)
        content_type = request.data.get("contentType", Entry.ContentType.PLAIN)

        if content_type not in ALLOWED_CONTENT_TYPES:
            return Response({"detail": "Invalid contentType"}, status=400)
        
        visibility = request.data.get("visibility", Entry.Visibility.PUBLIC)
        if visibility not in [
            Entry.Visibility.PUBLIC,
            Entry.Visibility.UNLISTED,
            Entry.Visibility.FRIENDS,
        ]:
            return Response({"detail": "Invalid visibility"}, status=400)
        
        entry = Entry.objects.create(
            author=author,
            title=title,
            description=request.data.get("description", ""),
            content=content,
            contentType=content_type,
            visibility=visibility,
        )

        push_entry_to_followers(entry)

        return Response(EntrySerializer(entry).data,status = 201)


@extend_schema(methods=['GET'], responses=EntrySerializer, description="Retrieve an entry for a specific author.")
@extend_schema(methods=['PUT'], request=EntrySerializer, responses=EntrySerializer, description="Update a specific author's entry.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete a specific author's entry.")
@api_view(["GET", "PUT", "DELETE"])
def entry_detail_crud(request, author_serial, entry_serial):
    """
    GET: Retrieve an Entry
    PUT: Update an existing Entry
    DELETE: Soft delete an Entry
    """
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, serial=entry_serial)

    if request.method == "GET":
        if entry.visibility == Entry.Visibility.DELETED:
            return Response({"detail": "Entry not found"}, status=404)

        if entry.visibility in [Entry.Visibility.PUBLIC, Entry.Visibility.UNLISTED]:
            return Response(EntrySerializer(entry, context={"request": request}).data, status=200)

        if entry.visibility == Entry.Visibility.FRIENDS:
            if not request.user.is_authenticated or not hasattr(request.user, 'author'):
                return Response({"detail": "Authentication required"}, status=401)
            
            request_author = request.user.author
            if request_author != author and not friends(author, request_author):
                return Response({"detail": "Entry not found"}, status=404)
                
            return Response(EntrySerializer(entry, context={"request": request}).data, status=200)

        return Response({"detail": "Entry not found"}, status=404)
    
    if not request.user.is_authenticated:
        return Response({"detail": "Authentication required"}, status=401)

    if entry.author != author:
        return Response({"detail": "Entry not found"}, status=404)

    me = get_object_or_404(Author, user=request.user)
    if me != author:
        return Response({"detail": "Not Allowed"}, status=403)

    previous_visibility = entry.visibility
    
    if request.method == "PUT":
        if entry.visibility == Entry.Visibility.DELETED:
            return Response({"detail": "Cannot edit a deleted entry"}, status=400)

        title = request.data.get("title")
        content = request.data.get("content")
        if not title or not content:
            return Response({"detail": "title and content are required"}, status=400)
        content_type = request.data.get("contentType", entry.contentType)

        if content_type not in ALLOWED_CONTENT_TYPES:
            return Response({"detail": "Invalid contentType"}, status=400)

        visibility = request.data.get("visibility", entry.visibility)
        if visibility not in [
            Entry.Visibility.PUBLIC,
            Entry.Visibility.UNLISTED,
            Entry.Visibility.FRIENDS,
            Entry.Visibility.DELETED,
        ]:
            return Response({"detail": "Invalid visibility"}, status=400)
        entry.visibility = visibility
        entry.contentType = content_type
        entry.title = title
        entry.content = content
        entry.description = request.data.get("description", entry.description)
        entry.save()

        push_entry_to_followers(entry, previous_visibility)

        return Response(EntrySerializer(entry).data, status=200)

    entry.visibility = Entry.Visibility.DELETED
    entry.save(update_fields=["visibility"])

    push_entry_to_followers(entry, previous_visibility)

    return Response(status=204)


@extend_schema(methods=['GET'], responses=EntrySerializer(many=True), description="Get a list of all entries by a specific author.")
@api_view(["GET"])
def my_entries_api(request, author_serial):
    """
    Get: Retrieve all available non-deleted Entries belonging to the author
    """
    if not request.user.is_authenticated:
        return Response({"detail": "Authentication required"}, status=401)

    author = get_object_or_404(Author, serial=author_serial)
    me = get_object_or_404(Author, user=request.user)

    if me != author:
        return Response({"detail": "Not Allowed"}, status=403)

    entries = (
        Entry.objects
        .filter(author=author)
        .exclude(visibility=Entry.Visibility.DELETED)
        .order_by("-published")
    )

    return Response(EntrySerializer(entries, many=True).data, status=200)
    
@extend_schema(methods=['GET'], responses=CommentSerializer(many=True), description="List all comments globally.")
@extend_schema(methods=['POST'], request=CommentSerializer, responses={201: CommentSerializer}, description="Create a new comment globally.")
@api_view(['GET', 'POST'])
def comment_list_api(request):
    """List all comments or create a new comment"""
    if request.method == 'GET':
        comments = Comment.objects.all()
        serializer = CommentSerializer(comments, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)
            
        serializer = CommentSerializer(data=request.data)
        if serializer.is_valid():
            author = get_object_or_404(Author, user=request.user)
            serializer.save(author=author)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

@extend_schema(methods=['GET'], responses={200:None, 204:None, 404:None}, description="Check if an author has already liked a comment. 200=No, 204=Yes, 404=No Entry")
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def comment_like_check_api(request, author_serial, entry_serial, comment_fqid, actor_serial):
    actor = request.user.author
    comment = get_object_or_404(Comment, id=unquote(comment_fqid))

    doesLikeExist = Like.objects.filter(object_url=comment.id, author=actor).exists()

    return Response(status=204 if doesLikeExist else 200)



@extend_schema(methods=['GET'], responses=CommentSerializer, description="Retrieve a specific comment.")
@extend_schema(methods=['PUT'], request=CommentSerializer, responses=CommentSerializer, description="Update a specific comment.")
@extend_schema(methods=['DELETE'], responses={204: None}, description="Delete a specific comment.")
@api_view(['GET', 'PUT', 'DELETE'])
def comment_detail_api(request, serial):
    """Retrieve, update or delete a comment"""
    comment = get_object_or_404(Comment, serial=serial)
    
    if request.method == 'GET':
        serializer = CommentSerializer(comment)
        return Response(serializer.data)
    
    if not request.user.is_authenticated:
        return Response({"error": "Authentication required"}, status=401)
    
    if request.user != comment.author.user:
        return Response({"error": "Permission denied"}, status=403)
    
    if request.method == 'PUT':
        serializer = CommentSerializer(comment, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    
    elif request.method == 'DELETE':
        comment.delete()
        return Response(status=204)


@extend_schema(methods=['GET'], responses=CommentSerializer(many=True), description="Get a paginated list of comments for an entry.")
@api_view(["GET"])
def entry_comments_api(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)

    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    # Determine if likes should be included based on visibility
    include_like_src = entry.visibility in ["PUBLIC", "UNLISTED"]

    if entry.visibility == "FRIENDS":
        include_like_src = False
        if request.user.is_authenticated and hasattr(request.user, 'author'):
            request_author = request.user.author
            if not friends(author, request_author): return Response(status=404)

    if request.method == "GET":
        page = 0
        size = 0
        try:
            page = int(request.query_params.get('page', 1))
            if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
            size = int(request.query_params.get('size', 10))
            if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"})
        if page < 1:
            page = 1
        if size < 1:
            size = 5

        qs = Comment.objects.filter(entry=entry).order_by("-published")
        count = qs.count()

        start = (page - 1) * size
        end = start + size
        page_qs = qs[start:end]

        src = CommentSerializer(
            page_qs,
            many=True,
            context={"request": request, "include_like_src": include_like_src},
        ).data

        return Response({
            "type": "comments",
            "web": entry.web,
            "id": f"{entry.id}/comments",
            "page_number": page,
            "size": size,
            "count": count,
            "src": src,
        })


@extend_schema(methods=['GET'], responses=LikeSerializer(many=True), description="Get a list of likes for a specific entry.")
@api_view(["GET"])
def entry_likes_api(request, author_serial, entry_serial):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    if entry.visibility == Entry.Visibility.DELETED or (entry.visibility == Entry.Visibility.FRIENDS and (not request.user.is_authenticated or not friends(author, request.user.author))):
        return Response(status=404)

    page = 0
    size = 0
    try:
        page = int(request.query_params.get('page', 1))
        if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
        size = int(request.query_params.get('size', 10))
        if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"})
    if page < 1: page = 1
    if size < 1: size = 50

    qs = Like.objects.filter(object_url=entry.id).order_by("-published")
    count = qs.count()

    start = (page - 1) * size
    end = start + size
    page_qs = qs[start:end]

    src = LikeSerializer(page_qs, many=True, context={"request": request}).data

    return Response({
        "type": "likes",
        "web": entry.web,
        "id": f"{entry.id}/likes",
        "page_number": page,
        "size": size,
        "count": count,
        "src": src,
    })

@extend_schema(methods=['GET'], responses=LikeSerializer(many=True), description="Get a list of likes for a specific comment.")
@api_view(["GET"])
def comment_likes_api(request, author_serial, entry_serial, comment_fqid):
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)
    comment = get_object_or_404(Comment, entry=entry, id=unquote(comment_fqid))

    if not can_view_entry(request.user, entry):
        return Response(status=404)

    page = 0
    size = 0
    try:
        page = int(request.query_params.get('page', 0))
        if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
        size = int(request.query_params.get('size', 0))
        if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"})
    if page < 1: page = 1
    if size < 1: size = 50

    qs = Like.objects.filter(object_url=comment.id).order_by("-published")

    count = qs.count()

    start = (page - 1) * size
    end = start + size
    page_qs = qs[start:end]

    src = LikeSerializer(page_qs, many=True, context={"request": request}).data

    return Response({
        "type": "likes",
        "web": comment.web or entry.web,
        "id": f"{comment.id}/likes",
        "page_number": page,
        "size": size,
        "count": count,
        "src": src,
    })

@extend_schema(
    methods=['GET'],
    responses=OpenApiTypes.OBJECT,
    description="Get a paginated list of likes made by this author.",
)
@extend_schema(
    methods=['POST'],
    request=inline_serializer(  # Found this serializer thinig to be able to make custom request formats
        name="LikeCreateRequest",
        fields={
            "object": drf_serializers.CharField(),
        },
    ),
    responses={201: LikeSerializer, 400: OpenApiTypes.OBJECT},
    description="Create a like for an entry or comment on behalf of this author.",
)
@api_view(["GET", 'POST'])
def liked_list_api(request, author_serial):
    """
    GET: a list of likes by AUTHOR_SERIAL
    """
    author = get_object_or_404(Author, serial=author_serial)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)

        if request.user.author != author:
            return Response({"error": "Permission denied"}, status=403)

        object_id = request.data.get("object", "")

        if not object_id: return Response({"error":"object required"}, status=400)

        # Stop duplicate liking
        if Like.objects.filter(object_url=object_id, author=author): return Response(status=409)

        entry_exists = Entry.objects.filter(id=object_id).exists()
        comment_exists = Comment.objects.filter(id=object_id).exists()

        if not entry_exists and not comment_exists: return Response(status=404)

        like = Like.objects.create(object_url=object_id, author=author)

        if entry_exists:
            entry = Entry.objects.get(id=object_id)
            if not can_view_entry(request.user, entry): return Response(status=404)
            foreign_author = entry.author
        else:
            comment = Comment.objects.get(id=object_id)
            if not can_view_entry(request.user, comment.entry): return Response(status=404)
            foreign_author = comment.entry.author
        
        if foreign_author.remote: send(foreign_author.host, f"{foreign_author.id.rstrip('/')}/inbox/", serialize(like))

        return Response(serialize(like), status=201)


    qs = Like.objects.filter(author=author).order_by("-published")

    visible_likes = [like for like in qs if can_view_like(request.user, like)]
    
    page = 0
    size = 0
    try:
        page = int(request.query_params.get('page', 0))
        if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
        size = int(request.query_params.get('size', 0))
        if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
    except ValueError as e:
        return Response({'errors': f"Error in query params: {str(e)}"})
    if page < 1: page = 1
    if size < 1: size = 50
    
    count = len(visible_likes)
    start = (page - 1) * size
    end = start + size
    page_qs = visible_likes[start:end]

    src = LikeSerializer(page_qs, many=True, context={"request": request}).data

    return Response({
        "type": "likes",
        "page_number": page,
        "size": size,
        "count": count,
        "src": src,
    })

@extend_schema(methods=['GET'], responses=LikeSerializer, description="Get a specific like made by this author.")
@api_view(["GET"])
def liked_detail_api(request, author_serial, like_serial):
    author = get_object_or_404(Author, serial=author_serial)
    like = get_object_or_404(Like, author=author, serial=like_serial)
    
    return Response(LikeSerializer(like).data)

@extend_schema(methods=['GET'], responses=CommentSerializer(many=True), description="Get a list of comments made by this author.")
@extend_schema(methods=['POST'], request=CommentSerializer, responses={201: CommentSerializer}, description="Create a new comment locally.")
@api_view(["GET", "POST"])
def commented_list_api(request, author_serial):
    author = get_object_or_404(Author, serial=author_serial)
    
    if request.method == "GET":
        is_public = Q(entry__visibility__in=['PUBLIC', 'UNLISTED'])
        
        visible_conditions = is_public

        if request.user.is_authenticated:
            is_owner = Q(entry__author=request.user.author)
            
            is_friend = Q(
                entry__visibility='FRIENDS',
                entry__author__followers=request.user.author,
                entry__author__following=request.user.author
            )
        
            visible_conditions |= is_owner | is_friend

        qs = Comment.objects.filter(
            visible_conditions,
            author=author
        ).order_by("-published").distinct()
        
        page = 0
        size = 0
        try:
            page = int(request.query_params.get('page', 0))
            if not page: return Response({'errors': 'Page number query parameter required.'}, status=400)
            size = int(request.query_params.get('size', 0))
            if not size: return Response({'errors': 'Page size query parameter required.'}, status=400)
        except ValueError as e:
            return Response({'errors': f"Error in query params: {str(e)}"})
        if page < 1: page = 1
        if size < 1: size = 50
        
        start = (page - 1) * size
        end = start + size
        page_qs = qs[start:end]
        
        src = serialize(page_qs, many=True, context={"request": request})
        return Response({
            'type': 'comments',
            'page_number': page,
            'size': size,
            'count': len(src),
            'src':src
        }, status=200)    # Commented api should just list them paginated not all that extra info, that's for entry based comment API

    elif request.method == "POST":
        if not request.user.is_authenticated:
            return Response({"error": "Authentication required"}, status=401)
            
        commenter = request.user.author
            
        comment_text = request.data.get("comment", "")
        content_type = request.data.get("contentType", "text/markdown")
        
        # Accommodate object or object_url depending on payloads (I originally did object_url and object but realized it has to be entry but keeping the other just in case)
        entry_id = request.data.get("entry") or request.data.get("object") or request.data.get("object_url")
        
        if not comment_text:
            return Response({"error": "comment is required"}, status=400)
            
        if not entry_id:
            return Response({"error": "entry is required"}, status=400)
            
        entry = Entry.objects.filter(id=entry_id).first()
        if not entry:
            return Response({"error": "Target entry not found"}, status=404)
        
        if entry.visibility == Entry.Visibility.FRIENDS and not friends(commenter, entry.author): return Response(status=403)
            
        comment = Comment.objects.create(
            author=commenter,
            entry=entry,
            comment=comment_text,
            contentType=content_type,
            web=entry.web,
        )

        # If the other is from a remote node we send it off to their inbox, otherwise just make a notification here
        if entry.author.remote:
            target_url = f"{entry.author.id.rstrip('/')}/inbox"
            send(entry.author.host, target_url, serialize(comment))
        else:
            Notification.objects.create(
                recipient=entry.author,
                content=comment
            )

        out = CommentSerializer(
            comment,
            context={"request": request},
        ).data

        return Response(out, status=201)

@extend_schema(methods=['GET'], responses=CommentSerializer, description="Get a specific comment made by this author.")
@api_view(["GET"])
def commented_detail_api(request, author_serial, comment_serial):
    author = get_object_or_404(Author, serial=author_serial)
    comment = get_object_or_404(Comment, author=author, serial=comment_serial)
    if comment.entry.visibility == Entry.Visibility.FRIENDS and (not request.user.is_authenticated or not friends(comment.entry.author, request.user.author)):
            return Response(status=403)
    return Response(CommentSerializer(comment, context={"request": request}).data)

def stream_view(request):
    if request.user.is_authenticated:
        try:
            current_author = Author.objects.get(user=request.user)
            following_authors = current_author.following.all()
            friend_authors = [
                author for author in following_authors
                if friends(current_author, author)
            ]

            entries = Entry.objects.exclude(
                visibility=Entry.Visibility.DELETED
            ).filter(
                Q(visibility=Entry.Visibility.PUBLIC) |
                Q(visibility=Entry.Visibility.UNLISTED, inboxes__recipient=current_author, author__in=following_authors) |
                Q(visibility=Entry.Visibility.FRIENDS, inboxes__recipient=current_author, author__in=friend_authors) |
                Q(author=current_author)
            ).distinct().order_by('-published')

        except Author.DoesNotExist:
            entries = Entry.objects.filter(
                visibility=Entry.Visibility.PUBLIC
            ).order_by('-published')
            current_author = None
    else:
        # Not logged in - only public entries
        entries = Entry.objects.filter(
            visibility=Entry.Visibility.PUBLIC
        ).order_by('-published')
        current_author = None

    for entry in entries:
        if entry.contentType == "text/markdown":
            entry.rendered_content = commonmark(entry.content)
        else:
            entry.rendered_content = entry.content

    return render(request, 'distribution/stream.html', {
        'entries': entries,
        'current_author': current_author
    })


@login_required(login_url='/login/')
def create_entry_view(request):
    # Get the current author
    current_author = get_object_or_404(Author, user=request.user)

    if request.method == 'POST':
        form = EntryForm(request.POST, request.FILES)   
        #added this to allow uploading images in entry
        image_file = request.FILES.get("image")

        if form.is_valid():
            ctype = form.cleaned_data["contentType"]
            image = form.cleaned_data.get("image")

            # IMAGE POSTS
            if ctype in [Entry.ContentType.PNG, Entry.ContentType.JPEG]:

                if not image:
                    form.add_error("image", "Please upload an image.")
                    return render(request, "distribution/create_entry.html", {
                        "form": form,
                        "hosted_images": HostedImage.objects.order_by("-published"),
                        })

                # convert uploaded image to base64
                raw_bytes = image.read()
                b64 = base64.b64encode(raw_bytes).decode("utf-8")

                entry = Entry.objects.create(
                    author=current_author,
                    title=form.cleaned_data["title"],
                    description=form.cleaned_data["description"],
                    content=b64,
                    contentType=ctype,
                    visibility=form.cleaned_data["visibility"],
                )

                if entry: push_entry_to_followers(entry)

                return redirect("distribution:stream")

            # TEXT / MARKDOWN POSTS
            content = (form.cleaned_data.get("content") or "").strip()
            if not content:
                form.add_error("content", "Content is required for non-image posts.")
                return render(request, "distribution/create_entry.html", {"form": form})

            entry = Entry.objects.create(
                author=current_author,
                title=form.cleaned_data["title"],
                description=form.cleaned_data["description"],
                content=content,
                contentType=ctype,
                visibility=form.cleaned_data["visibility"],
            )

            if entry: push_entry_to_followers(entry)

            return redirect("distribution:stream")
    else:
        form = EntryForm()

    hosted_images = HostedImage.objects.order_by("-published")

    return render(request, 'distribution/create_entry.html', {
        'form': form,
        'hosted_images': hosted_images,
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

def _require_staff(request):
    return request.user.is_authenticated and request.user.is_staff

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
        if form.is_valid():
            ctype = form.cleaned_data["contentType"]

            # For pushing to audience
            prev_visibility = entry.visibility

            entry.title = form.cleaned_data["title"]
            entry.description = form.cleaned_data["description"]
            entry.visibility = form.cleaned_data["visibility"]
            entry.contentType = ctype

            # An Image
            if ctype in [Entry.ContentType.PNG, Entry.ContentType.JPEG]:
                image = form.cleaned_data.get("image")

                # If they uploaded a new image, replace it
                if image:
                    if image.size > 2 * 1024 * 1024:
                        form.add_error("image", "Image too large (max 2MB).")
                        return render(request, "distribution/edit_entry.html", {
                            "form": form,
                            "entry": entry,
                            "hosted_images": hosted_images,
                            })

                    raw_bytes = image.read()
                    entry.content = base64.b64encode(raw_bytes).decode("utf-8")
                # If they didn't upload a new one,
                # just keep the existing base64 content (do nothing)
            
            #Just text
            else:
                content = (form.cleaned_data.get("content") or "").strip()
                if not content:
                    form.add_error("content", "Content is required for non-image posts.")
                    return render(request, "distribution/edit_entry.html", {
                        "form": form,
                        "entry": entry,
                        "hosted_images": hosted_images,
                        })
                entry.content = content

            entry.save()

            push_entry_to_followers(entry, prev_visibility)

            return redirect("distribution:entry-detail", author_serial=entry.author.serial, entry_serial=entry.serial)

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

    return render(request, "distribution/edit_entry.html", {
        "form": form,
        "entry": entry,
        "hosted_images": hosted_images,
        })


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

def url_to_base64(url):
    """
    Converts from a URL to base64
    """
    resp = requests.get(url)
    if resp.status_code != 200:
        raise ValueError(f"Could not fetch image: {url}")

    content_type = resp.headers.get("Content-Type", "image/png")
    encoded = base64.b64encode(resp.content).decode("utf-8")
    return content_type, encoded

def base64_to_data_url(content_type, b64_string):
    """
    Converts a base64 to a URL
    """
    return f"data:{content_type};base64,{b64_string}"

@extend_schema(
    methods=['GET'],
    responses={
        (200, 'image/png'): OpenApiTypes.BINARY,
        (200, 'image/jpeg'): OpenApiTypes.BINARY,
        404: None,
    },
    description="Return the raw binary image content for an image entry.",
)
@api_view(["GET"])
def entry_image_api(request, author_serial, entry_serial):
    """
    Returns the raw binary image for entries.
    """
    author = get_object_or_404(Author, serial=author_serial)
    entry = get_object_or_404(Entry, author=author, serial=entry_serial)

    if entry.visibility == Entry.Visibility.DELETED:
        return Response(status=404)

    if entry.visibility == Entry.Visibility.FRIENDS and (not request.user.is_authenticated or not friends(request.user.author, author)): return Response(status=404)

    if entry.contentType == Entry.ContentType.PNG:
        mime = 'image/png'
    elif entry.contentType == Entry.ContentType.JPEG:
        mime = 'image/jpeg'

    else:
        return Response(status=404)

    raw_bytes = base64.b64decode(entry.content)
    return HttpResponse(raw_bytes, content_type=mime)


def _encode_uploaded_image(image_file):
    content_type = getattr(image_file, "content_type", None)
    if content_type not in {"image/png", "image/jpeg"}:
        return None, None, "Only PNG and JPEG are allowed."

    raw_bytes = image_file.read()
    if not raw_bytes:
        return None, None, "Uploaded image is empty."

    encoded = base64.b64encode(raw_bytes).decode("utf-8")
    return content_type, encoded, None

@extend_schema(methods=['GET'], responses=HostedImageSerializer(many=True), description="List all hosted images (Admin only).")
@extend_schema(methods=['POST'], request=HostedImageSerializer, responses={201: HostedImageSerializer}, description="Upload a new image to the server (Admin only).")
@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, FormParser])
def hosted_image_list_api(request):
    """GET: List all hosted images
       POST: Upload a new image to the server (Admin only)"""
    if not _require_staff(request):
        return Response({"error": "Admin only"}, status=403)

    if request.method == "GET":
        qs = HostedImage.objects.order_by("-published")[:200]
        return Response(HostedImageSerializer(qs, many=True, context={"request": request}).data)

    author = get_object_or_404(Author, user=request.user)

    image_file = request.FILES.get("image")
    if not image_file:
        return Response({"image": ["This field is required."]}, status=400)

    alt = request.data.get("alt", "")
    content_type, encoded, error = _encode_uploaded_image(image_file)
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
def hosted_image_detail_api(request, serial):
    """GET: Retrieve details of a hosted image
       DELETE: Delete a hosted image (Admin only)"""
    if not _require_staff(request):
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
def hosted_image_content_api(request, serial):
    """Serve the raw image content for a hosted image"""
    hosted = get_object_or_404(HostedImage, serial=serial)

    try:
        image_bytes = base64.b64decode(hosted.content)
    except Exception:
        return Response({"error": "Stored image is invalid."}, status=500)

    return HttpResponse(image_bytes, content_type=hosted.contentType)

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

        content_type, encoded, error = _encode_uploaded_image(image_file)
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

        return render(request, "distribution/image_upload.html", {
            "hosted": hosted,
            "markdown": md,
            "hosted_images": HostedImage.objects.order_by("-published"),
        })

    return render(request, "distribution/image_upload.html", {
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



# for user search
@extend_schema(methods=['GET'], responses=OpenApiTypes.OBJECT, description="Search for authors by displayName or github. Returns JSON for the Live Search dropdown.")
@api_view(['GET'])
@permission_classes([IsAuthenticated]) 
def search_users(request):
    """
    Search for authors by displayName or github
    Returns JSON for the Live Search dropdown
    """
    query = request.query_params.get('q', '').strip()
    
    if not query:
        return Response({'results': []})

    authors = Author.objects.filter(
        Q(displayName__icontains=query) | Q(github__icontains=query)
    ).only('displayName', 'serial')[:10]

    data = [
        {
            'displayName': author.displayName,
            'serial': str(author.serial),
        } for author in authors
    ]
    
    return Response({'results': data})