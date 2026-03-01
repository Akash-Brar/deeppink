from django.urls import path, include
from . import views
import django.contrib.auth.views as auth_views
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

    path('', views.home_page, name='home'),

    path("authors/<uuid:author_serial>/entries/<uuid:entry_serial>/", views.entry_detail_page, name="entry-detail-page"),

    path("images/upload/", views.image_upload_page, name="image-upload-page"),

    path("api/images/", views.hosted_image_list_api, name="hosted-image-list-api"),
    path("api/images/<uuid:serial>/", views.hosted_image_detail_api, name="hosted-image-detail-api"),

    path('api/authors/', views.author_list_api, name='author-list-api'),
    path('api/authors/<uuid:serial>/', views.author_detail_api, name='author-detail-api'),

    path('api/authors/<uuid:recipient_serial>/inbox/', views.inbox_api, name='inbox-api'), # For getting all notifications or making a new one
    path('api/authors/<uuid:recipient_serial>/inbox/<uuid:notification_serial>/', views.inbox_detail_api, name='inbox-detail-api'),  # For getting the details of a specific notificaiton

    path('api/authors/<uuid:author_serial>/followers/', views.follower_list_api, name='follower-list-api'),
    path('api/authors/<uuid:author_serial>/followers/<path:foreign_author_fqid>', views.follow_response_api, name='follower-api'),
    path('api/authors/<uuid:author_serial>/following/', views.following_list_api, name='following-list-api'),
    path('api/authors/<uuid:author_serial>/following/<path:foreign_author_fqid>', views.following_api, name='following-api'),
    path('api/authors/<uuid:author_serial>/follow_requests/', views.follow_request_list_api, name='follow-request-list-api'),

    path('api/entries/', views.entry_list_api, name='entry-list-api'),
    path('api/entries/<uuid:serial>/', views.entry_detail_api, name='entry-detail-api'),

    path('api/authors/<uuid:author_serial>/entries/', views.create_entry, name='author-entry-create'),
    path('api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/', views.entry_detail_crud, name='author-entry-detail'),
    path("api/authors/<uuid:author_serial>/entries/mine/", views.my_entries_api, name="my-entries-api"),

    path('api/comments/', views.comment_list_api, name='comment-list-api'),
    path('api/comments/<uuid:serial>/', views.comment_detail_api, name='comment-detail-api'),

    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/", views.entry_comments_api, name="entry-comments-api"),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/likes/", views.entry_likes_api, name="entry-likes-api"),
    path("api/authors/<uuid:author_serial>/entries/<uuid:entry_serial>/comments/<path:comment_fqid>/likes/", views.comment_likes_api, name="comment-likes-api"),
    
    path("api/authors/<uuid:author_serial>/liked/", views.liked_list_api, name="liked-list-api"),
    path("api/authors/<uuid:author_serial>/liked/<uuid:like_serial>/", views.liked_detail_api, name="liked-detail-api"),
    
    path("api/authors/<uuid:author_serial>/commented/", views.commented_list_api, name="commented-list-api"),
    path("api/authors/<uuid:author_serial>/commented/<uuid:comment_serial>/", views.commented_detail_api, name="commented-detail-api"),

    path('stream/', views.stream_view, name='stream'),
    path('explore/', views.explore_view, name='explore'),
    path('entries/create/', views.create_entry_view, name='create-entry'),


]