from django.urls import path, include
from . import views, api
import django.contrib.auth.views as auth_views
# Add this new import for Swagger
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
app_name = "distribution"

urlpatterns = [
    path('signup/', views.signup_view, name='signup'),
    path('pending-approval/', views.pending_approval_view, name='pending_approval'),
    path('inbox/', views.inbox_view, name='inbox'),

    #these are handled by django with its built in auth views
    # https://docs.djangoproject.com/en/6.0/topics/auth/default/
    path('login/', auth_views.LoginView.as_view(template_name='distribution/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='/login/'), name='logout'),

    path('authors/<uuid:serial>/', views.profile_view, name='profile'), # For viewing an author's profile page
    path('authors/<uuid:serial>/edit/', views.profile_edit_view, name='profile-edit'),

    path('', views.stream_view, name='home'),

    path("authors/<uuid:author_serial>/entries/<uuid:entry_serial>/", views.entry_detail_page, name="entry-detail-page"),

    path("images/upload/", views.image_upload_page, name="image-upload-page"),
    path("images/<uuid:serial>/delete/", views.delete_hosted_image_page, name="delete-hosted-image-page"),

    #for api documentation with swagger
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='distribution:schema'), name='api-docs'),


    # API endpoints
    path("api/images/", views.hosted_image_list_api, name="hosted-image-list-api"),
    path("api/images/<uuid:serial>/", views.hosted_image_detail_api, name="hosted-image-detail-api"),
    path("api/images/<uuid:serial>/content/", views.hosted_image_content_api, name="hosted-image-content-api"),

    path('api/authors/', views.author_list_api, name='author-list-api'),
    path('api/authors/<uuid:serial>/', views.author_detail_api, name='author-detail-api'),

    path('api/authors/<uuid:recipient_serial>/inbox/', views.inbox_api, name='inbox-api'), # For getting all notifications or making a new one
    path('api/authors/<uuid:recipient_serial>/inbox/<uuid:notification_serial>/', views.inbox_detail_api, name='inbox-detail-api'),  # For getting the details of a specific notificaiton

    path('api/authors/<uuid:author_serial>/followers/', views.follower_list_api, name='follower-list-api'),
    path('api/authors/<uuid:author_serial>/followers/<path:foreign_author_fqid>', views.follow_response_api, name='follower-api'),
    path('api/authors/<uuid:author_serial>/following/', views.following_list_api, name='following-list-api'),
    path('api/authors/<uuid:author_serial>/following/<path:foreign_author_fqid>', views.following_api, name='following-api'),
    path('api/authors/<uuid:author_serial>/follow_requests/', views.follow_request_list_api, name='follow-request-list-api'),
    path('api/authors/<uuid:author_serial>/follow_requests/<path:foreign_author_fqid>', views.outbound_follow_request_api, name='outbound-follow-request-api'),

    path('api/entries/', views.entry_list_api, name='entry-list-api'),
    path('api/entries/<uuid:serial>/', views.entry_detail_api, name='entry-detail-api'),

    # For checking if a user has already liked an object without grabbing all their likes or searching through the likes
    # Must be authenticated because otherwise how would you have liked it??
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/likes/<uuid:actor_serial>', views.entry_like_check_api, name='entry-like-check-api'),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/likes/<uuid:actor_serial>', views.comment_like_check_api, name='comment-like-check-api'),

    path('api/authors/<uuid:author_serial>/entries/', views.create_entry, name='author-entry-create'),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/', views.entry_detail_crud, name='author-entry-detail'),
    path("api/authors/<uuid:author_serial>/entries/mine/", views.my_entries_api, name="my-entries-api"),

    path('api/comments/', views.comment_list_api, name='comment-list-api'),
    path('api/comments/<uuid:serial>/', views.comment_detail_api, name='comment-detail-api'),

    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/", views.entry_comments_api, name="entry-comments-api"),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/likes/", views.entry_likes_api, name="entry-likes-api"),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/likes/", views.comment_likes_api, name="comment-likes-api"),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/image", views.entry_image_api, name="entry-image-api"),
    
    path("api/authors/<uuid:author_serial>/liked/", views.liked_list_api, name="liked-list-api"),
    path("api/authors/<uuid:author_serial>/liked/<uuid:like_serial>/", views.liked_detail_api, name="liked-detail-api"),
    
    path("api/authors/<uuid:author_serial>/commented/", views.commented_list_api, name="commented-list-api"),
    path("api/authors/<uuid:author_serial>/commented/<uuid:comment_serial>/", views.commented_detail_api, name="commented-detail-api"),

    path('stream/', views.stream_view, name='stream'),
    path('explore/', views.explore_view, name='explore'),
    path('entries/create/', views.create_entry_view, name='create-entry'),

    path('authors/<uuid:author_serial>/entries/<uuid:entry_serial>/', views.entry_detail_view, name='entry-detail'),

    path('my-entries/', views.my_entries_view, name='my-entries'),
    path('authors/<uuid:author_serial>/entries/<uuid:entry_serial>/delete/', views.delete_entry_view, name='delete-entry'),
    path('authors/<uuid:author_serial>/entries/<uuid:entry_serial>/edit/', views.edit_entry_view, name='edit-entry'),

    # For all the FQID api stuff
    path('api/authors/<path:author_fqid>/commented/', api.fqid_author_commented_api, name='fqid-author-commented-api'),
    path('api/authors/<path:author_fqid>/liked/', api.fqid_author_liked_api, name='fqid-author-liked-api'),
    path('api/authors/<path:author_fqid>/', api.fqid_author_api, name='fqid-author-api'),
    path('api/entries/<path:entry_fqid>/comments/', api.fqid_entry_comments_api, name='fqid-entry-comments-api'),
    path('api/entries/<path:entry_fqid>/likes/', api.fqid_entry_likes_api, name='fqid-entry-likes-api'),
    path('api/entries/<path:entry_fqid>/image/', api.fqid_entry_image_api, name='fqid-entry-image-api'),
    path('api/entries/<path:entry_fqid>/', api.fqid_entry_api, name='fqid-entry-api'),
    path('api/liked/<path:like_fqid>/', api.fqid_liked_api, name='fqid-liked-api'),
    path('api/commented/<path:comment_fqid>/', api.fqid_commented_api, name='fqid-commented-api'),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/', api.single_entry_comment_api, name='entry-single-comment-api'),

]