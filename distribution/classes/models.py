import uuid
from django.db import models
from django.contrib.auth.models import User
# Import and usage in the notifications from django documentation, at https://docs.djangoproject.com/en/5.0/ref/contrib/contenttypes/#generic-relations, accessed Feb 17th 2026
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
# https://medium.com/@aymanfekri/supercharge-your-django-app-with-uuids-b97eeb7cc5c6
from django.utils import timezone
from django.core.exceptions import ValidationError

class Author(models.Model):
    # FQID (Fully Qualified ID) is the primary key. E.g., http://127.0.0.1:8000/api/authors/123
    id = models.URLField(primary_key=True, max_length=500, blank=True)
    serial = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    
    # Local authors have a User account. Remote authors will have this set to Null.
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True)
    
    # Making this asymmetrical and have a different related name from the field name allows
    # For author.following.all() to represent all the people that an author is following
    # And for author.followers.all() to represent all the authors related to this one, meaning they are followers
    following = models.ManyToManyField('self', related_name='followers', symmetrical=False, blank=True)

    host = models.URLField(max_length=255, blank=False, null=False)
    displayName = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    github = models.URLField(blank=True, null=True)
    profileImage = models.TextField(blank=True, null=True)
    profileImageContentType = models.CharField(max_length=100, blank=True, null=True)
    web = models.URLField(max_length=500, blank=False, null=False)


    # Make a remote flag that doesn't get serialized so that we can easily tell if this person is remote
    remote = models.BooleanField(null=False, default=False)
    # If they are remote, store a reference to their node with cascading delete so that removing a node removes all their authors
    node = models.ForeignKey('RemoteNode', on_delete=models.CASCADE, null=True, blank=True)

    # override init so that we can grab web root before we crash if we are passing it in the creation
    def __init__(self, *args, **kwargs):
        self._web_root = kwargs.pop('web_root', None)
        super().__init__(*args, **kwargs)

    def save(self, *args, **kwargs):
        web_root = kwargs.pop('web_root', None) or self._web_root
        kwargs.pop('web', None)  # we always build it so we don't need it

        # Make sure we don't include the "api/" at the end of host for internal use
        if self.host:
            clean_host = self.host.rstrip('/')
            clean_host = clean_host.removesuffix('/api')
            self.host = clean_host

        if not self.id:
            self.id = f"{self.host}/api/authors/{self.serial}"

        if not self.web:
            # web_root is required on first creation
            if not web_root:
                raise ValidationError(
                    "Author creation failed: You must explicitly provide 'web_root' with the current FQ root.")
            self.web = f"{web_root.rstrip('/')}/authors/{self.serial}"

        super().save(*args, **kwargs)

    @property
    def profile_image_data_url(self):
        if self.profileImage and self.profileImageContentType:
            return f"data:{self.profileImageContentType};base64,{self.profileImage}"
        return None

    def __str__(self):
        return self.displayName


class Entry(models.Model):
    class Visibility(models.TextChoices):
        PUBLIC = 'PUBLIC', 'Public'
        FRIENDS = 'FRIENDS', 'Friends-Only'
        UNLISTED = 'UNLISTED', 'Unlisted'
        DELETED = 'DELETED', 'Deleted'

    class ContentType(models.TextChoices):
        MARKDOWN = 'text/markdown', 'Markdown'
        PLAIN = 'text/plain', 'Plain Text'
        BASE64 = 'application/base64', 'Base64'
        PNG = 'image/png;base64', 'PNG Image'
        JPEG = 'image/jpeg;base64', 'JPEG Image'
        HYBRID = 'text+image', 'Hybrid'

    id = models.URLField(primary_key=True, max_length=500, blank=True)
    serial = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    
    author = models.ForeignKey(Author, on_delete=models.CASCADE, related_name='entries')
    
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    contentType = models.CharField(max_length=50, choices=ContentType.choices, default=ContentType.PLAIN)
    content = models.TextField()
    published = models.DateTimeField(default=timezone.now, db_index=True)
    visibility = models.CharField(max_length=20, choices=Visibility.choices, default=Visibility.PUBLIC, db_index=True)
    web = models.URLField(max_length=500, blank=True, null=True)
    github_id = models.CharField(max_length=255, blank=True, null=True, unique=True) # for keeping track of github entries
    image_base64 = models.TextField(blank=True, null=True)
    image_content_type = models.CharField(max_length=100, blank=True, null=True)
    @property
    def image_data_url(self):
        if self.image_base64 and self.image_content_type:
            return f"data:{self.image_content_type};base64,{self.image_base64}"
        return None
    
    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"{self.author.id}/entries/{self.serial}"
            
            if not self.web:
                clean_host = self.author.host.rstrip('/')
                self.web = f"{clean_host}/authors/{self.author.serial}/entries/{self.serial}"
                
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """
        Soft delete: Instead of removing the row from the database,
        I am changing its visibility to DELETED to keep it in the admin logs.
        This is for one of my user stories - ethan
        """
        self.visibility = self.Visibility.DELETED
        self.save()

    def __str__(self):
        return f"{self.title} by {self.author.displayName}"


class Comment(models.Model):
    id = models.URLField(primary_key=True, max_length=500, blank=True)
    serial = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    
    author = models.ForeignKey(Author, on_delete=models.CASCADE)
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name='comments')
    
    comment = models.TextField()
    contentType = models.CharField(max_length=50, default='text/markdown')
    published = models.DateTimeField(default=timezone.now)
    web = models.URLField(max_length=500, blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"{self.author.id}/commented/{self.serial}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Comment by {self.author.displayName} on {self.entry.title}"


class Like(models.Model):
    id = models.URLField(primary_key=True, max_length=500, blank=True)
    serial = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    
    author = models.ForeignKey(Author, on_delete=models.CASCADE)
    
    object_url = models.URLField(max_length=500, blank=False, null=False) 
    published = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if not self.id:
            self.id = f"{self.author.id}/liked/{self.serial}"
        super().save(*args, **kwargs)
        
    def __str__(self):
        return f"Like by {self.author.displayName}"



class FollowRequest(models.Model):
    actor = models.ForeignKey(Author, on_delete=models.CASCADE, related_name='following_requests')
    object = models.ForeignKey(Author, on_delete=models.CASCADE, related_name='follower_requests')
    
    summary = models.CharField(max_length=255, blank=True)
    
    status = models.CharField(
        max_length=20, 
        choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], 
        default='pending'
    )
    
    class Meta:
        unique_together = ('actor', 'object')

    def __str__(self):
        return f"{self.actor.displayName} wants to follow {self.object.displayName}"


class Notification(models.Model):
    id = models.URLField(primary_key=True, max_length=500, blank=True)
    serial = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)

    recipient = models.ForeignKey(Author, on_delete=models.CASCADE, related_name='notifications')
    timestamp = models.DateTimeField(auto_now_add=True)

    # The summary will be the same as the string of the notification
    @property
    def summary(self):
        return str(self.content)
    
    """
    This is what creates the relation from Notification model to the rest.
    When creating a notification you must specify the content_type (e.g. content_type = FollowRequest)
    You must specify the id of the object that the notification is about (e.g. object_id = followObject.id)
    You must then specify the object reference (e.g. content_object = followObject)
    
    When you are going to access the underlying object, you wanna reference content_object (e.g. For a follow request: my_notification.content_object.summary)
    """
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=255) # Since the ids are URLs
    content = GenericForeignKey('content_type', 'object_id')

    # Allows easy displaying later on since whoever made the other models added str defs (I love you thank you)
    def __str__(self):
        return str(self.content)

    # Create custom save to make sure id is created
    def save(self, *args, **kwargs):
        if not self.id:
            # Recipient ID should be FQ at this point
            self.id = f'{self.recipient.id}/inbox/{self.serial}'
        super().save(*args, **kwargs)

class HostedImage(models.Model):
    id = models.URLField(primary_key=True, max_length=500, blank=True)  # FQID
    serial = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)

    uploader = models.ForeignKey(Author, on_delete=models.CASCADE, related_name="hosted_images")
    contentType = models.CharField(max_length=100, null=True, blank=True)
    content = models.TextField(null=True, blank=True)
    alt = models.CharField(max_length=200, blank=True)
    published = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.id:
            clean_host = self.uploader.host.rstrip("/")
            self.id = f"{clean_host}/api/images/{self.serial}"
        super().save(*args, **kwargs)

    @property
    def data_url(self):
        return f"data:{self.contentType};base64,{self.content}"

    def __str__(self):
        return f"HostedImage {self.serial}"


class InboxEntry(models.Model):
    recipient = models.ForeignKey(Author, on_delete=models.CASCADE, related_name="inbox_entries")
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="inboxes")
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("recipient", "entry")
        indexes = [
            models.Index(fields=["recipient"]),
            models.Index(fields=["entry"]),
        ]

    def __str__(self):
        return f"{self.recipient_id} <= {self.entry_id}"

class RemoteNode(models.Model):
    host = models.URLField(primary_key=True, max_length=500, blank=False, null=False)
    
    # For identifying hosts in a human readable way
    nodeName = models.CharField(max_length=200, null=False, blank=False, unique=True)

    nodeUser = models.OneToOneField(User, on_delete=models.SET_NULL, null=True, blank=True)

    username = models.CharField(max_length=200, blank=False, null=False)
    password = models.CharField(max_length=200, blank=False, null=False)

    def save(self, *args, **kwargs):
        # Try our best to enforce the internal host representation without /api
        if self.host:
            clean_host = self.host.rstrip('/')
            clean_host = clean_host.removesuffix('/api')
            self.host = clean_host
        super().save(*args, **kwargs)

class Message(models.Model):
    id = models.BigAutoField(primary_key=True)
    node = models.ForeignKey(RemoteNode, on_delete=models.CASCADE, related_name='+')

    payload = models.JSONField(default=dict)

class EntryDelivery(models.Model):
    """
    Records remote recipients that have successfully received a copy of an entry.
    This gives us a stable resend target list for later edits/deletes.
    """
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="deliveries")
    recipient_id = models.URLField(max_length=500)
    recipient_host = models.URLField(max_length=500)
    delivered_at = models.DateTimeField(auto_now_add=True)
    last_attempt_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("entry", "recipient_id")
        indexes = [
            models.Index(fields=["recipient_id"]),
        ]

    def __str__(self):
        return f"{self.entry_id} -> {self.recipient_id}"
