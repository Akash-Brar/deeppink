# serializers here
from rest_framework import serializers
from .models import Author, Entry, Comment, Like, FollowRequest

class AuthorSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    url = serializers.URLField(source='web', read_only=True)
    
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
    
    class Meta:
        model = Entry
        fields = ['type', 'title', 'id', 'description', 'contentType', 
                  'content', 'author', 'published', 'visibility']
    
    def get_type(self, obj):
        return "post"