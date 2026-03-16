import requests
from requests.exceptions import RequestException
from django.db.models.query import QuerySet
from .models import RemoteNode, Like, Comment, FollowRequest, Notification, Author, Entry
from .serializers import LikeSerializer, CommentSerializer, FollowRequestSerializer, NotificationSerializer, AuthorSerializer, EntrySerializer

CONTENT_SERIALIZER_MAP = {
    Like: LikeSerializer,
    Comment: CommentSerializer,
    FollowRequest: FollowRequestSerializer,
    Author: AuthorSerializer,
    Notification: NotificationSerializer,
    Entry: EntrySerializer
}

def get_serializer(obj, **kwargs):
    if isinstance(obj, QuerySet): return CONTENT_SERIALIZER_MAP.get(obj.model)
    return CONTENT_SERIALIZER_MAP.get(type(obj))

def serializer(obj, **kwargs):
    return get_serializer(obj)(obj, **kwargs)

def serialize(obj, **kwargs):
    return serializer(obj, **kwargs).data

def send(host, target_url, payload):
    try:
        # We are going to need to send out authorization along with the information
        remote = RemoteNode.objects.get(host=host)

        response = requests.post(
            url=target_url,
            json=payload,
            auth=(remote.username, remote.password),
            timeout=5
        )

        response.raise_for_status()

        return True

    except RequestException as e:
        print(f"Failed to send payload to {target_url}. Error: {e}")
        return False
    except RemoteNode.DoesNotExist:
        print(f"Remote node for host {host} not found in database.")
        return False

def friends(author_a: Author, author_b: Author) -> bool:
    afb = author_b in author_a.followers.all()
    bfa = author_a in author_b.followers.all()
    return afb and bfa

def following(author_a: Author, author_b: Author) -> bool:
    return author_a in author_b.followers.all()

def status(author_a: Author, author_b: Author) -> str:
    is_friend = friends(author_a, author_b)
    is_following = following(author_a, author_b)
    is_followed = following(author_b, author_a)
    made_request = FollowRequest.objects.filter(actor=author_a, object=author_b).exists()
    has_request = FollowRequest.objects.filter(actor=author_b, object=author_a).exists()
    return "Friends" if is_friend else "HANDLE" if has_request else "Unfollow" if is_following else "Unsend Request" if made_request else "Follow Back" if is_followed else "Follow"

def push_entry_to_followers(entry: Entry, prev_status: Entry.Visibility = None):
    author = entry.author
    visibility = entry.visibility
    if visibility == Entry.Visibility.PUBLIC or visibility == Entry.Visibility.UNLISTED:
        recipients = author.followers.all()
    elif visibility == Entry.Visibility.FRIENDS:
        recipients = [f for f in author.followers.all() if friends(author, f)]
    elif visibility == Entry.Visibility.DELETED:
        if prev_status == Entry.Visibility.FRIENDS:
            recipients = [f for f in author.followers.all() if friends(author, f)]
        else:
            recipients = author.followers.all()
    else:
        return

    entry_data = serialize(entry)

    for follower in recipients:
        if follower.remote:
            target_url = f"{follower.id.rstrip('/')}/inbox"
            send(follower.host, target_url, entry_data)
        else:
            Notification.objects.create(
                recipient=follower,
                content=entry
            )