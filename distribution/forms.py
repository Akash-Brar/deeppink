# This file contains custom forms for the app
#extending Django's default UserCreationForm to also collect 
# the 'displayName' and 'github' fields required for our Author model
# https://medium.com/@colinatjku/customizing-django-usercreationform-create-users-via-signup-8a9e4190e7ef

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm
from .classes.models import Entry

class AuthorRegistrationForm(UserCreationForm):
    displayName = forms.CharField(
        max_length=255, 
        required=True, 
        help_text="The name shown to other users on the network."
    )
    github = forms.URLField(
        required=False, 
        help_text="Optional: A link to your GitHub profile."
    )

    class Meta:
        model = User
        # UserCreationForm automatically handles the password confirmation fields, so we only need the basic User fields here
        fields = ['username', 'email']


class EntryForm(forms.Form):
    title = forms.CharField(max_length=255)
    description = forms.CharField(required=False)
    content = forms.CharField(widget=forms.Textarea, required=False)

    contentType = forms.ChoiceField(choices=[
        (Entry.ContentType.PLAIN, "text/plain"),
        (Entry.ContentType.MARKDOWN, "text/markdown"),
        (Entry.ContentType.PNG, "image/png;base64"),
        (Entry.ContentType.JPEG, "image/jpeg;base64"),
        (Entry.ContentType.HYBRID, "hybrid"),
    ])

    image_file = forms.FileField(required=False)

    visibility = forms.ChoiceField(choices=[
        (Entry.Visibility.PUBLIC, 'Public'),
        (Entry.Visibility.UNLISTED, 'Unlisted'),
        (Entry.Visibility.FRIENDS, 'Friends Only'),
    ])