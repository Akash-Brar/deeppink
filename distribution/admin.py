from django.contrib import admin
from .classes.models import Author, Entry, Comment, Like, FollowRequest, Notification, Message, InboxEntry, RemoteNode, HostedImage

# Register models for Django admin interface
admin.site.register(Author)
admin.site.register(Entry)
admin.site.register(Comment)
admin.site.register(Like)
admin.site.register(FollowRequest)
admin.site.register(Notification)
admin.site.register(InboxEntry)
admin.site.register(Message)
admin.site.register(RemoteNode)
admin.site.register(HostedImage)
