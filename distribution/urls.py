from django.urls import path, include
import django.contrib.auth.views as auth_views
# Add this new import for Swagger
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
app_name = "distribution"

from . import api, views

urlpatterns = [

    path('', views.stream_view, name='home'),

    # ======== AUTH VIEWS ========
    path('signup/', views.signup_view, name='signup'),
    path('pending-approval/', views.pending_approval_view, name='pending_approval'),
    path('inbox/', views.inbox_view, name='inbox'),

    #these are handled by django with its built in auth views
    # https://docs.djangoproject.com/en/6.0/topics/auth/default/
    path('login/', auth_views.LoginView.as_view(template_name='distribution/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='/login/'), name='logout'),

    # ======== AUTHOR VIEWS ========
    path('authors/<uuid:serial>/', views.profile_view, name='profile'), # For viewing an author's profile page
    path('authors/<uuid:serial>/edit/', views.profile_edit_view, name='profile-edit'),

    # ======== AUTHOR APIS ========
    path('api/authors/', api.author_list_api, name='author-list-api'),
    path('api/authors/<uuid:serial>/', api.author_detail_api, name='author-detail-api'),

    # ======== IMAGE VIEWS ========
    path("images/upload/", views.image_upload_page, name="image-upload-page"),
    path("images/<uuid:serial>/delete/", views.delete_hosted_image_page, name="delete-hosted-image-page"),

    # ======== IMAGE APIS ========
    path("api/images/", api.hosted_image_list_api, name="hosted-image-list-api"),
    path("api/images/<uuid:serial>/", api.hosted_image_detail_api, name="hosted-image-detail-api"),
    path("api/images/<uuid:serial>/content/", api.hosted_image_content_api, name="hosted-image-content-api"),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/image", api.entry_image_api, name="entry-image-api"),

    # ======== API DOCS ========
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='distribution:schema'), name='api-docs'),

    # ======== FOLLOW APIS ========
    path('api/authors/<uuid:author_serial>/followers/', api.follower_list_api, name='follower-list-api'),
    path('api/authors/<uuid:author_serial>/following/', api.following_list_api, name='following-list-api'),
    path('api/authors/<uuid:author_serial>/follow_requests/', api.follow_request_list_api, name='follow-request-list-api'),

    # ======== ENTRY VIEWS ========
    path('entries/create/', views.create_entry_view, name='create-entry'),
    path('my-entries/', views.my_entries_view, name='my-entries'),
    path('authors/<uuid:author_serial>/entries/<uuid:entry_serial>/delete/', views.delete_entry_view, name='delete-entry'),
    path('authors/<uuid:author_serial>/entries/<uuid:entry_serial>/edit/', views.edit_entry_view, name='edit-entry'),
    path('authors/<uuid:author_serial>/entries/<uuid:entry_serial>/', views.entry_detail_view, name='entry-detail'),

    # ======== ENTRY APIS ========
    path('api/authors/<uuid:author_serial>/entries/', api.create_entry, name='author-entry-create'),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/', api.entry_detail_crud, name='author-entry-detail'),
    path("api/authors/<uuid:author_serial>/entries/mine/", api.my_entries_api, name="my-entries-api"),
    path('api/entries/', api.entry_list_api, name='entry-list-api'),
    path('api/entries/<uuid:serial>/', api.entry_detail_api, name='entry-detail-api'),

    # ======== LIKE APIS ========
    # For checking if a user has already liked an object without grabbing all their likes or searching through the likes
    # Must be authenticated because otherwise how would you have liked it??
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/likes/<uuid:actor_serial>', api.entry_like_check_api, name='entry-like-check-api'),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/likes/", api.entry_likes_api, name="entry-likes-api"),
    path("api/authors/<uuid:author_serial>/liked/", api.liked_list_api, name="liked-list-api"),
    path("api/authors/<uuid:author_serial>/liked/<uuid:like_serial>/", api.liked_detail_api, name="liked-detail-api"),


    # ======== COMMENT APIS ========
    path('api/comments/', api.comment_list_api, name='comment-list-api'),
    path('api/comments/<uuid:serial>/', api.comment_detail_api, name='comment-detail-api'),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/", api.entry_comments_api, name="entry-comments-api"),
    path("api/authors/<uuid:author_serial>/commented/", api.commented_list_api, name="commented-list-api"),
    path("api/authors/<uuid:author_serial>/commented/<uuid:comment_serial>/", api.commented_detail_api, name="commented-detail-api"),


    # ======== CONTENT VIEWS ========
    path('stream/', views.stream_view, name='stream'),

    # ======== CONTENT APIS ========
    path('api/authors/<uuid:recipient_serial>/inbox/', api.inbox_api, name='inbox-api'), # For getting all notifications or making a new one
    path('api/authors/<uuid:recipient_serial>/inbox/<uuid:notification_serial>/', api.inbox_detail_api, name='inbox-detail-api'),  # For getting the details of a specific notificaiton

    # ======== SEARCH APIS ========
    path('api/search/', api.search_users, name='search'),

    # ======== REMOTE-NODE VIEWS ========
    path('admin/remotes/<str:nodeName>/edit/', views.edit_remote_node_view, name='edit-remote-node'),
    path('admin/remotes/create/', views.create_remote_node_view, name='create-remote-node'),

    # ======== REMOTE-NODE APIS ========
    path('admin/remotes/', api.remote_node_list_api, name='remote-node-list-api'),
    path('admin/remotes/users/', api.node_user_list_api, name='node-user-list-api'),
    path('admin/remotes/users/<str:username>/', api.node_user_detail_api, name='node-user-detail-api'),
    path('admin/remotes/<str:nodeName>/', api.remote_node_detail_api, name='remote-node-detail-api'), 
    
    # ======== ADMIN VIEWS ========
    path('admin/dash/', views.admin_dash_view, name='admin-dash'),

    # ======== FQID APIS (has to be last since <path:> is greedy and takes everything, and urls are evaluated top down) ========
    path('api/entries/<path:entry_fqid>/comments/', api.fqid_entry_comments_api, name='fqid-entry-comments-api'),
    path('api/entries/<path:entry_fqid>/likes/', api.fqid_entry_likes_api, name='fqid-entry-likes-api'),
    path('api/entries/<path:entry_fqid>/image/', api.fqid_entry_image_api, name='fqid-entry-image-api'),
    path('api/entries/<path:entry_fqid>/', api.fqid_entry_api, name='fqid-entry-api'),
    path('api/liked/<path:like_fqid>/', api.fqid_liked_api, name='fqid-liked-api'),
    path('api/commented/<path:comment_fqid>/', api.fqid_commented_api, name='fqid-commented-api'),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/likes/<uuid:actor_serial>', api.comment_like_check_api, name='comment-like-check-api'),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/likes/", api.comment_likes_api, name="comment-likes-api"),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/', api.single_entry_comment_api, name='entry-single-comment-api'),
    path('api/authors/<uuid:author_serial>/followers/<path:foreign_author_fqid>', api.follow_response_api, name='follower-api'),
    path('api/authors/<uuid:author_serial>/following/<path:foreign_author_fqid>', api.following_api, name='following-api'),
    path('api/authors/<uuid:author_serial>/follow_requests/<path:foreign_author_fqid>', api.outbound_follow_request_api, name='outbound-follow-request-api'),
    path('api/authors/<path:author_fqid>/liked/', api.fqid_author_liked_api, name='fqid-author-liked-api'),
    path('api/authors/<path:author_fqid>/commented/', api.fqid_author_commented_api, name='fqid-author-commented-api'),
    path('api/authors/<path:author_fqid>/', api.fqid_author_api, name='fqid-author-api'),
]
