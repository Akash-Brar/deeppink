# serializers here
from rest_framework import serializers
from .models import Author, Entry, Comment, Like, FollowRequest

class AuthorSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    url = serializers.URLField(source='web', read_only=True)
    id = serializers.URLField(read_only=True)  # FQID
    
    class Meta:
        model = Author
        fields = ['type', 'id', 'url', 'host', 'displayName', 'github', 
                  'profileImage', 'web']
        read_only_fields = ['id', 'host', 'web']
    
    def get_type(self, obj):
        return "author"
    
class EntrySerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)
    id = serializers.URLField(read_only=True)  # FQID
    comments = serializers.SerializerMethodField()
    likes = serializers.SerializerMethodField()
    
    class Meta:
        model = Entry
        fields = ['type', 'title', 'id', 'description', 'contentType', 
                  'content', 'author', 'published', 'visibility', 'comments', 'likes']
        read_only_fields = ['id', 'published', 'author']
    
    def get_type(self, obj):
        return "post"
    
    def get_likes(self, obj):
        # Query likes by object_url matching this entry's ID
        return Like.objects.filter(object_url=obj.id).count()
    
    def get_comments(self, obj):
        # Get comments for this entry
        comments = obj.comments.all()  # This works because you have related_name='comments' on Comment.entry
        return CommentSerializer(comments, many=True).data
    
class CommentSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)
    id = serializers.URLField(read_only=True)  # FQID
    
    class Meta:
        model = Comment
        fields = ['type', 'author', 'comment', 'contentType', 'published', 'id']
        read_only_fields = ['id', 'published', 'author']
    
    def get_type(self, obj):
        return "comment"
    
class LikeSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    author = AuthorSerializer(read_only=True)
    object = serializers.URLField(source='object_url')  # Maps to the spec's 'object' field
    
    class Meta:
        model = Like
        fields = ['type', 'author', 'object', 'published']
        read_only_fields = ['published', 'author']
    
    def get_type(self, obj):
        return "like"
    
class FollowRequestSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    actor = AuthorSerializer(read_only=True)
    object = AuthorSerializer(read_only=True)
    
    class Meta:
        model = FollowRequest
        fields = ['type', 'summary', 'actor', 'object', 'status']
        read_only_fields = ['status']
    
    def get_type(self, obj):
        return "follow"