import requests
import base64
from requests.exceptions import RequestException
from django.db.models.query import QuerySet
import concurrent.futures
from thefuzz import fuzz
from ..classes.models import RemoteNode, Like, Comment, FollowRequest, Notification, Author, Entry, EntryDelivery, InboxEntry
from ..classes.serializers import LikeSerializer, CommentSerializer, FollowRequestSerializer, NotificationSerializer, AuthorSerializer, EntrySerializer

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

class Methods:
    POST = requests.post
    PUT = requests.put
    DELETE = requests.delete
    GET = requests.get
    

def send(host, target_url, payload, method:Methods=Methods.GET):
    try:
        # We are going to need to send out authorization along with the information
        remote = RemoteNode.objects.get(host=host)

        response = method(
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
    

def get_authors(item_count:int, query:str='') -> Author:
    # Gets local authors that fit the query and randomly grabs some remote authors to introduce new authors to our node
    # Use a thread pool so that each one only takes max 1 second, so that we don't delay the response to the user

    combined_authors = []

    def fetch_node(remote):
        # Get a single page of authors from each node
        try:
            url = f"{remote.host.rstrip('/')}/api/authors?page=1&size={item_count}"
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

    # De-duplicate
    unique_authors_dict = {author['id']: author for author in combined_authors}
    local_authors = Author.objects.all()
    final_results = []
    author_objects = []
    for author in unique_authors_dict.values():
        # Only keep them if they match the search term
        if query in display.lower() or query in github.lower():
            
            # Use serializer to check if the data is valid
            serializer = AuthorSerializer(data=author)
            
            if serializer.is_valid():
                # Take out the validated data because we need to update or create, and serializers throw on existing items
                v_data = serializer.validated_data
                
                # Make the object but don't save it yet
                a_obj = Author(
                    id=v_data.get('id', author.get('id')), # Fallback to original ID if read-only ignores it
                    displayName=v_data.get('displayName', ''),
                    host=v_data.get('host', ''),
                    github=v_data.get('github'),
                    profileImage=v_data.get('profileImage'),
                    web=v_data.get('web'),
                    remote=True  
                )
                
                author_objects.append(a_obj)
                final_results.append(author)    # Since the items are already in serialized form, we leave em

    remote_authors = []
    # Don't update host or web since those can't change
    if author_objects:
        remote_authors = Author.objects.bulk_create(
            author_objects,
            ignore_conflicts=True
        )

    # Combine the results
    final_results = list(local_authors) + remote_authors

    # Sorts based on how similar it is to the query
    final_results.sort(
        key=lambda author: fuzz.partial_ratio(query, author.displayName),  # In case of Nones
        reverse=True
    )

    return final_results[:item_count]
    

def get_author(fqid:str, host:str=""):
    # Gets an author either locally or fetches from their node
    # Creates a local object for the author if they don't exist locally
    # Returns None if we got no response

    author_local = Author.objects.filter(id=fqid, host__contains=host).first()

    if not author_local:

        remote_node = RemoteNode.objects.filter(host__istartswith="")

        # Since authors profiles are always public
        response = requests.get(url=fqid, timeout=3)

        if response.status_code == 200:
            data = response.json()
            serializer = AuthorSerializer(data=data)
            if serializer.is_valid():
                serializer.save(remote=True)
                return serializer.data
        
        # Either we failed to get anything from the server or the returned author information wasn't valid
        return None

    return serialize(author_local)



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
    return "Friends" if is_friend else "HANDLE" if has_request else "Unfollow" if is_following else "Unsend Request" if made_request else "Follow Back" if is_followed else "Follow"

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
    success = send(recipient_host, _inbox_url_for_author_id(recipient_id), serialize(entry))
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

def can_view_entry(user, entry):
    # Admins can always view all entries
    if user.is_superuser:
        return True
    if user.is_authenticated and user.is_staff:
        return True
    if entry.visibility == Entry.Visibility.PUBLIC:
        return True
    if entry.visibility == Entry.Visibility.UNLISTED:
        return True
    if entry.visibility == Entry.Visibility.FRIENDS:
        if not user.is_authenticated or not hasattr(user, "author"):
            return False
        return user.author == entry.author or friends(entry.author, user.author)
    return False  # DELETED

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
    if content_type not in {"image/png", "image/jpeg"}:
        return None, None, "Only PNG and JPEG are allowed."

    raw_bytes = image_file.read()
    if not raw_bytes:
        return None, None, "Uploaded image is empty."

    encoded = base64.b64encode(raw_bytes).decode("utf-8")
    return content_type, encoded, None

def require_staff(request):
    return request.user.is_authenticated and request.user.is_staff