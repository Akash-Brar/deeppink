from django.urls import path
from . import views
import django.contrib.auth.views as auth_views
app_name = "distribution"

urlpatterns = [
    path('signup/', views.signup_view, name='signup'),
    path('pending-approval/', views.pending_approval_view, name='pending_approval'),

    #these are handled by django with its built in auth views
    # https://docs.djangoproject.com/en/6.0/topics/auth/default/
    path('login/', auth_views.LoginView.as_view(template_name='distribution/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='/login/'), name='logout'),

    path('', views.home_page, name='home'),




]