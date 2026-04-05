import requests
import base64
from requests.exceptions import RequestException
from django.db.models.query import QuerySet
import concurrent.futures
from django.contrib.auth.models import User 
from thefuzz import fuzz
from ..classes.models import RemoteNode, Like, Comment, FollowRequest, Notification, Author, Entry, EntryDelivery, InboxEntry
from ..classes.serializers import LikeSerializer, CommentSerializer, FollowRequestSerializer, NotificationSerializer, AuthorSerializer, EntrySerializer, RemoteNodeSerializer, UserSerializer

CONTENT_SERIALIZER_MAP = {
    Like: LikeSerializer,
    Comment: CommentSerializer,
    FollowRequest: FollowRequestSerializer,
    Author: AuthorSerializer,
    Notification: NotificationSerializer,
    Entry: EntrySerializer,
    RemoteNode: RemoteNodeSerializer,
    User: UserSerializer
}

def get_serializer(obj, **kwargs):
    if isinstance(obj, QuerySet): return CONTENT_SERIALIZER_MAP.get(obj.model)
    return CONTENT_SERIALIZER_MAP.get(type(obj))

def serializer(obj, **kwargs):
    return get_serializer(obj)(obj, **kwargs)

def serialize(obj, **kwargs):
    return serializer(obj, **kwargs).data

class Methods:
    POST = requests.post
    PUT = requests.put
    DELETE = requests.delete
    GET = requests.get
    

def send(host, target_url, payload=None, method:Methods=Methods.GET):
    try:
        # We are going to need to send out authorization along with the information'
        remote = RemoteNode.objects.get(host__icontains=host.rstrip('/').removesuffix('/api'))

        if method == Methods.GET:
            response = method(
                url=target_url,
                auth=(remote.username, remote.password),
                timeout=5
            )
        else:
            response = method(
                url=target_url.rstrip('/')+'/',
                json=payload,
                auth=(remote.username, remote.password),
                timeout=5
            )

        response.raise_for_status()

        if method==Methods.GET:
            return response
        return True

    except RequestException as e:
        print(f"Failed to send payload to {target_url}. Error: {e}")
        return False
    except RemoteNode.DoesNotExist:
        print(f"Remote node for host {host} not found in database.")
        return False
    

def get_authors(request, fetch_count:int|None, item_count:int, query:str='') -> list[Author]:
    # Gets local authors that fit the query and randomly grabs some remote authors to introduce new authors to our node
    # Use a thread pool so that each one only takes max 1 second, so that we don't delay the response to the user

    combined_authors = []

    def fetch_node(remote):
        # Get a single page of authors from each node
        try:
            url = f"{remote.host.rstrip('/')}/api/authors?page=1&size={fetch_count}" if fetch_count else f"{remote.host.rstrip('/')}/api/authors"
            response = requests.get(url, auth=(remote.username, remote.password), timeout=1)
            if response.status_code == 200:
                data = response.json()
                return data.get('authors', [])
        except Exception as e:
            print(f"Failed {remote.host}: {e}")
        return []

    with concurrent.futures.ThreadPoolExecutor() as executor:
        results = executor.map(fetch_node, RemoteNode.objects.all())
        for r in results:
            combined_authors.extend(r)

    # De-duplicate by FQID
    unique_authors_dict = {author['id']: author for author in combined_authors}

    for author in unique_authors_dict.values():
        raw_id = author.get('id', '').strip()
        display_name = author.get('displayName', '').strip()
        host = author.get('host', '').strip()

        # Skip authors that are missing required fields
        if not raw_id or not display_name or not host:
            continue

        get_author(request, fqid=raw_id, author=author)

    # Now all known authors (local + newly upserted remote) are in the DB
    all_authors = Author.objects.all()

    # Sorts based on how similar it is to the query
    if query:
        scored = sorted(
            [
                (a, fuzz.partial_ratio(query.lower(), a.displayName.lower()))
                for a in all_authors
            ],
            key=lambda x: x[1],
            reverse=True
        )
        # Only return authors with a meaningful match score
        filtered = [a for a, score in scored if score >= 70]
        return filtered[:item_count]
    
    return list(all_authors[:item_count])

    return scored[:item_count]
    

def get_author(request, fqid:str=None, author=None, remote=True):
    # Gets an author either locally or fetches from their node
    # Creates a local object for the author if they don't exist locally
    # Returns the Author model instance, or None if we got no response

    # If we got dict data, get the FQID from it
    if author and not fqid:
        fqid = author.get('id')

    if not fqid:
        return None

    # Check if we already know this author locally
    author_local = Author.objects.filter(id=fqid).first()
    if author_local:
        return author_local

    # Not local try to create from provided dict data
    if author:
        a_serializer = AuthorSerializer(data=author)
        host = author.get('host', '')
        if host:
            host = host.rstrip('/').removesuffix('/api')
        
        if a_serializer.is_valid() and not remote:
            return a_serializer.save(host=host, web_root=request.build_absolute_uri('/'), remote=remote, node=None, fqid=fqid)
        elif a_serializer.is_valid() and remote:
            # We need to know their host if they are remote
            if not host:
                return None
            # If we have a node to store it with we use it, otherwise we don't have a known node, and reject it
            node = RemoteNode.objects.filter(host=host).first()
            if not node:
                return None
            return a_serializer.save(host=host, web_root=request.build_absolute_uri('/'), remote=remote, node=node, fqid=fqid)
        return None

    # If no dict data provided try to fetch from their node using the FQID
    split_fqid = fqid.split('/')
    if len(split_fqid) < 3:
        return None

    host_domain = f"{split_fqid[0]}//{split_fqid[2]}"
    remote_node = RemoteNode.objects.filter(host__istartswith=host_domain).first()

    if not remote_node:
        return None

    try:
        response = requests.get(url=fqid, auth=(remote_node.username, remote_node.password), timeout=3)
    except Exception:
        return None

    if response.status_code == 200:
        data = response.json()
        a_serializer = AuthorSerializer(data=data)
        if a_serializer.is_valid():
            return a_serializer.save(web_root=request.build_absolute_uri('/'), remote=True, fqid=fqid)

    return None



def friends(author_a: Author, author_b: Author) -> bool:
    afb = author_b in author_a.followers.all()
    bfa = author_a in author_b.followers.all()
    return (afb and bfa) or (author_a == author_b)

def following(author_a: Author, author_b: Author) -> bool:
    return author_a in author_b.followers.all()

def status(author_a: Author, author_b: Author) -> str:
    is_friend = friends(author_a, author_b)
    is_following = following(author_a, author_b)
    is_followed = following(author_b, author_a)
    made_request = FollowRequest.objects.filter(actor=author_a, object=author_b).exists()
    has_request = FollowRequest.objects.filter(actor=author_b, object=author_a).exists()
    return "Friends" if is_friend else "HANDLE" if has_request else "Unsend Request" if made_request else "Unfollow" if is_following else "Follow Back" if is_followed else "Follow"

def _inbox_url_for_author_id(author_id: str) -> str:
    return f"{author_id.rstrip('/')}/inbox"


def entry_recipients_for_visibility(author: Author, visibility: Entry.Visibility):
    if visibility in {Entry.Visibility.PUBLIC, Entry.Visibility.UNLISTED}:
        return author.followers.all()
    if visibility == Entry.Visibility.FRIENDS:
        return [follower for follower in author.followers.all() if friends(author, follower)]
    return []


def current_entry_recipients(entry: Entry):
    return entry_recipients_for_visibility(entry.author, entry.visibility)


def current_remote_entry_recipients(entry: Entry):
    return [recipient for recipient in current_entry_recipients(entry) if recipient.remote]


def current_local_entry_recipients(entry: Entry):
    return [recipient for recipient in current_entry_recipients(entry) if not recipient.remote]


def record_entry_delivery_target(entry: Entry, recipient_id: str, recipient_host: str):
    delivery, _ = EntryDelivery.objects.update_or_create(
        entry=entry,
        recipient_id=recipient_id,
        defaults={"recipient_host": recipient_host},
    )
    return delivery


def record_entry_delivery(entry: Entry, recipient: Author):
    if not recipient.remote:
        return None
    return record_entry_delivery_target(entry, recipient.id, recipient.host)


def historical_entry_delivery_targets(entry: Entry):
    return {
        delivery.recipient_id: delivery.recipient_host
        for delivery in entry.deliveries.all()
    }


def previous_remote_entry_targets(entry: Entry, prev_status: Entry.Visibility = None):
    """
    Returns the remote authors who have already received this entry.
    For anything made before this model, we try to infer it from previous visibility
    """
    recorded_targets = historical_entry_delivery_targets(entry)
    if recorded_targets:
        return recorded_targets

    if prev_status is None:
        return {}

    fallback_recipients = entry_recipients_for_visibility(entry.author, prev_status)
    return {
        recipient.id: recipient.host
        for recipient in fallback_recipients
        if recipient.remote
    }


def send_entry_to_remote_target(entry: Entry, recipient_id: str, recipient_host: str):
    success = send(recipient_host, _inbox_url_for_author_id(recipient_id), serialize(entry), Methods.POST)
    if success:
        record_entry_delivery_target(entry, recipient_id, recipient_host)
    return success


def send_entry_to_remote_recipient(entry: Entry, recipient: Author):
    return send_entry_to_remote_target(entry, recipient.id, recipient.host)


def store_local_entry_delivery(entry: Entry, recipient: Author):
    delivery, _ = InboxEntry.objects.update_or_create(
        recipient=recipient,
        entry=entry,
    )
    return delivery


def push_entry_to_current_audience(entry: Entry, notify_local: bool = True):
    for recipient in current_remote_entry_recipients(entry):
        send_entry_to_remote_recipient(entry, recipient)

    if not notify_local:
        return

    for recipient in current_local_entry_recipients(entry):
        store_local_entry_delivery(entry, recipient)


def push_entry_edit_to_audience(entry: Entry, prev_status: Entry.Visibility = None, notify_local: bool = True):
    """
    Pushes the entry to anyone who should get it now plus anyone who already received a notification for it
    """
    remote_targets = previous_remote_entry_targets(entry, prev_status)

    for recipient in current_remote_entry_recipients(entry):
        remote_targets[recipient.id] = recipient.host

    for recipient_id, recipient_host in remote_targets.items():
        send_entry_to_remote_target(entry, recipient_id, recipient_host)

    if not notify_local:
        return

    for recipient in current_local_entry_recipients(entry):
        store_local_entry_delivery(entry, recipient)


def push_entry_delete_to_audience(entry: Entry, prev_status: Entry.Visibility = None):
    """
    Sends a deleted entry notification to everyone who previously got notified of this entry
    """
    for recipient_id, recipient_host in previous_remote_entry_targets(entry, prev_status).items():
        send_entry_to_remote_target(entry, recipient_id, recipient_host)


def push_entry_to_followers(entry: Entry, prev_status: Entry.Visibility = None):
    """
    Make sure the new recording is compatible with what we had before.
    """
    if entry.visibility == Entry.Visibility.DELETED:
        push_entry_delete_to_audience(entry, prev_status)
    elif prev_status is None:
        push_entry_to_current_audience(entry)
    else:
        push_entry_edit_to_audience(entry, prev_status)

def can_author_view_entry(author: Author, entry: Entry):
    """Check if an Author model instance has permission to view an Entry. Works for remote authors too."""
    if not entry:
        return False
    if entry.visibility == Entry.Visibility.DELETED:
        return False
    if entry.visibility in [Entry.Visibility.PUBLIC, Entry.Visibility.UNLISTED]:
        return True
    if entry.visibility == Entry.Visibility.FRIENDS:
        return author == entry.author or friends(entry.author, author)
    return False

def can_view_entry(user, entry):
    # Admins can always view all entries
    if user.is_superuser:
        return True
    if user.is_authenticated and user.is_staff:
        return True
    if not entry:
        return False
    if entry.visibility == Entry.Visibility.DELETED:
        return None
    if entry.visibility in [Entry.Visibility.PUBLIC, Entry.Visibility.UNLISTED]:
        return True
    # At this point we need to check authorization
    if not user.is_authenticated or not hasattr(user, "author"):
        return False
    return can_author_view_entry(user.author, entry)

def like_target(like):
    entry = Entry.objects.filter(id=like.object_url).first()
    if entry:
        return entry

    comment = Comment.objects.select_related("entry").filter(id=like.object_url).first()
    if comment:
        return comment.entry

    return None


def can_view_like(user, like):
    target_entry = like_target(like)
    if target_entry is None:
        return False  # Assume not

    return can_view_entry(user, target_entry)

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

def encode_uploaded_image(image_file):
    content_type = getattr(image_file, "content_type", None)
    if content_type not in {"image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp"}:
        return None, None, f"Unsupported image format: {content_type}. Please use PNG, JPEG, GIF, or WebP."

    raw_bytes = image_file.read()
    if not raw_bytes:
        return None, None, "Uploaded image is empty."

    encoded = base64.b64encode(raw_bytes).decode("utf-8")
    return content_type, encoded, None

def require_staff(request):
    return request.user.is_authenticated and request.user.is_staff