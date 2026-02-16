from django.contrib import admin
from .models import Author, Entry, Comment, Like, FollowRequest

# This allows you to see and edit these tables at the django admin
admin.site.register(Author)
admin.site.register(Entry)
admin.site.register(Comment)
admin.site.register(Like)
admin.site.register(FollowRequest)