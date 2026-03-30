# serializers here
from rest_framework import serializers
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth.models import User
from .models import Author, Entry, Comment, Like, FollowRequest, Notification, HostedImage, RemoteNode

class AuthorSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    id = serializers.URLField(read_only=True)  # FQID
    profileImage = serializers.SerializerMethodField()
    host = serializers.SerializerMethodField()
    
    class Meta:
        model = Author
        fields = ['type', 'id', 'host', 'displayName', 'description', 'github', 
                  'profileImage', 'web']
        read_only_fields = ['id', 'host', 'web', 'serial']

    def get_profileImage(self, obj):
        # Remote authors may already store a URL string in profileImage
        if obj.remote:
            return obj.profileImage or None

        # Local authors build data URL from DB-backed base64
        return obj.profile_image_data_url
    
    def get_type(self, obj):
        return "author"
    
    def get_host(self, obj):
        return f"{obj.host.rstrip('/')}/api/"

    def create(self, validated_data):
        # Pop custom kwargs that are for save(), not for Author.__init__()
        web_root = validated_data.pop('web_root', None)
        remote = validated_data.pop('remote', False)
        fqid = validated_data.pop('fqid', None)
        host = validated_data.pop('host', None)

        author = Author(**validated_data)
        
        if fqid:
            author.id = fqid
            
        author.remote = remote
        
        if host:
            host = host.rstrip('/').removesuffix('/api/')
            node = RemoteNode.objects.filter(host=host).first()
            author.node = node
            author.host = host
            
        author.save(web_root=web_root)
        
        return author

    def update(self, instance, validated_data):
        web_root = validated_data.pop('web_root', None)
        remote = validated_data.pop('remote', instance.remote)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.remote = remote
        instance.save(web_root=web_root)
        return instance

class AuthorProfileSerializer(AuthorSerializer):
    """
    This is the serializer for the Author when used in a Profile. It includes extraneous information that is not needed in embeddings like comments.
    """
    # We replace following with the single level serializers so we don't recurse into a stack overflow or sum
    following = AuthorSerializer(many=True, read_only=True)
    followers = serializers.SerializerMethodField()
    
    class Meta:
        model = Author
        fields = AuthorSerializer.Meta.fields + ['following', 'followers']

    def get_followers(self, obj):
        return AuthorSerializer(obj.followers.all(), many=True).data
    
class EntrySerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)
    id = serializers.URLField(read_only=True)  # FQID
    comments = serializers.SerializerMethodField()
    likes = serializers.SerializerMethodField()
    
    class Meta:
        model = Entry
        fields = ['type', 'title', 'id', 'web', 'description', 'contentType', 
                  'content', 'author', 'comments', 'likes', 'published', 'visibility']
        read_only_fields = ['id', 'published', 'author']
    
    def get_type(self, obj):
        return "entry"
    
    def get_comments(self, obj):
        """
        Spec wants comments to be a collection object.
        Default: first page, size=5, newest -> oldest.
        Only include src when allowed (public/unlisted, or friends-only when permitted).
        """
        request = self.context.get("request")
        include_src = self.context.get("include_comment_src", True)

        page_number = 1
        size = 5

        qs = obj.comments.all().order_by('-published')
        count = qs.count()

        src = []
        if include_src:
            src = CommentSerializer(
                qs[:size],
                many=True,
                context={"request": request, "include_like_src": True}
            ).data

        comments_id = f"{obj.id}/comments"
        comments_web = obj.web or None

        return {
            "type": "comments",
            "id": comments_id,
            "web": comments_web,
            "page_number": page_number,
            "size": size,
            "count": count,
            "src": src,
        }

    def get_likes(self, obj):
        """
        Spec wants likes to be a collection object.
        Default: first page, size=50, newest -> oldest.
        Only include src for public/unlisted (and optionally when friends-only permitted).
        """
        request = self.context.get("request")
        include_src = self.context.get("include_like_src", True)

        page_number = 1
        size = 50

        qs = Like.objects.filter(object_url=obj.id).order_by('-published')
        count = qs.count()

        src = []
        if include_src:
            src = LikeSerializer(qs[:size], many=True, context={"request": request}).data

        likes_id = f"{obj.id}/likes"
        likes_web = obj.web or None

        return {
            "type": "likes",
            "id": likes_id,
            "web": likes_web,
            "page_number": page_number,
            "size": size,
            "count": count,
            "src": src,
        }
    
    def to_internal_value(self, data):
        """To allow the serializer to accept any cased visibility"""
        mutable_data = data.copy() if hasattr(data, 'copy') else dict(data)

        if 'visibility' in mutable_data and isinstance(mutable_data['visibility'], str):
            mutable_data['visiblility'] = mutable_data['visibility'].upper()

        return super().to_internal_value(mutable_data)

# Christie, Tom. 2026. "Serializer Relations: Inspecting Relationships." Django REST Framework. https://www.django-rest-framework.org/api-guide/relations/#inspecting-relationships
class URLToEntryField(serializers.RelatedField):
    """
    Field that will serialize to and Entry URL but deserialize to an Entry
    """
    def to_representation(self, entry):
        return entry.id
    def to_internal_value(self, url):
        try:
            return self.get_queryset().get(id=url)
        except (ObjectDoesNotExist, ValueError, TypeError):
            raise serializers.ValidationError("Invalid entry ID provided.")

class CommentSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    serial = serializers.UUIDField(read_only=True)  # For comment liking and deleting. Should hopefully get ignored by other nodes
    author = AuthorSerializer(read_only=True)
    id = serializers.URLField(read_only=True)  # FQID
    entry = URLToEntryField(queryset=Entry.objects.all()) # Custom field here to go from Entry to FQID and FQID to Entry
    web = serializers.URLField(required=False, allow_null=True)
    likes = serializers.SerializerMethodField()

    """
    Since entry can't be readonly to have the custom hook we override the __init__ to make it read only after creation.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # If there was a comment actually given
        if self.instance is not None:
            self.fields['entry'].read_only = True
    
    class Meta:
        model = Comment
        fields = ['type', 'author', 'comment', 'contentType', 'published', 'id', 'serial', 'entry', 'web', 'likes']
        read_only_fields = ['id', 'serial', 'published', 'author']
    
    def get_type(self, obj):
        return "comment"

    def get_likes(self, obj):
        """
        Spec wants likes to be an object {type,id,web,page_number,size,count,src}
        For now: return first page with size=50
        """
        request = self.context.get("request")
        include_src = self.context.get("include_like_src", True)

        page_number = 1
        size = 50

        qs = Like.objects.filter(object_url=obj.id).order_by('-published')
        count = qs.count()

        src = []
        if include_src:
            src = LikeSerializer(qs[:size], many=True, context={"request": request}).data

        likes_id = f"{obj.id}/likes"
        likes_web = obj.web or obj.entry.web  # fallback

        return {
            "type": "likes",
            "id": likes_id,
            "web": likes_web,
            "page_number": page_number,
            "size": size,
            "count": count,
            "src": src,
        }

class LikeSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)
    object = serializers.URLField(source='object_url') 
    id = serializers.URLField(read_only=True)
    
    class Meta:
        model = Like
        fields = ['type', 'author', 'object', 'published', 'id']
        read_only_fields = ['published', 'author']
    
    def get_type(self, obj):
        return "like"
    
class FollowRequestSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    actor = AuthorSerializer(read_only=True)
    object = AuthorSerializer(read_only=True)
    state = serializers.CharField(source="status", read_only=True)
    
    class Meta:
        model = FollowRequest
        fields = ['type', 'summary', 'actor', 'object', 'state']
    
    def get_type(self, obj):
        return "follow"

class NotificationSerializer(serializers.ModelSerializer):
    recipient = AuthorSerializer(read_only=True)

    content = serializers.SerializerMethodField()

    # ID and type of the content that is contained within the notification for deserialization
    content_id = serializers.URLField(write_only=True)
    content_type = serializers.CharField(write_only=True)
    recipient_serial = serializers.UUIDField(write_only=True)
    
    class Meta:
        model = Notification
        fields = ['id', 'serial', 'recipient', 'timestamp', 'summary', 'content', 'content_type', 'content_id', 'recipient_serial']

    def get_content(self, obj):
        target = obj.content

        if isinstance(target, Entry):
            return EntrySerializer(target).data
        elif isinstance(target, Like):
            return LikeSerializer(target).data
        elif isinstance(target, Comment):
            return CommentSerializer(target).data
        elif isinstance(target, FollowRequest):
            return FollowRequestSerializer(target).data

        # Fallback in the case that it is some unknown type
        return str(target)

class HostedImageSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = HostedImage
        fields = [
            "type",
            "id",
            "serial",
            "contentType",
            "alt",
            "published",
            "image_url",
        ]
        read_only_fields = ["id", "serial", "published", "image_url"]

    def get_type(self, obj):
        return "image"

    def get_image_url(self, obj):
        request = self.context.get("request")
        if request is None:
            return f"{obj.id}/content/"
        return request.build_absolute_uri(f"/api/images/{obj.serial}/content/")

class RemoteNodeSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    
    class Meta:
        model = RemoteNode
        fields = ['type', 'host', 'nodeName', 'username', 'password']
    
    def get_type(self, obj):
        return "remote_node"

class UserSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    
    class Meta:
        model = User
        fields = ['type', 'username', 'password']
    
    def get_type(self, obj):
        return "user"