
# This file contains the logic for processing web requests and returning responses.

from django.shortcuts import render, redirect
from .forms import AuthorRegistrationForm
from .models import Author
from django.contrib.auth.decorators import login_required







# If the user clicks "Submit" on the form
def signup_view(request):
    
    if request.method == 'POST':
        form = AuthorRegistrationForm(request.POST)
        
        if form.is_valid():
            user = form.save(commit=False)
            
            user.is_active = False 
            user.save() 
            
            display_name = form.cleaned_data.get('displayName')
            github_url = form.cleaned_data.get('github')
            
            current_host = f"{request.scheme}://{request.get_host()}/"
            Author.objects.create(
                user=user,
                displayName=display_name,
                github=github_url,
                host=current_host
            )
            
            return redirect('distribution:pending_approval')
            
    # If they are just visiting the page for the first time (GET request)
    else:
        form = AuthorRegistrationForm()
        
    return render(request, 'distribution/signup.html', {'form': form})

# simple screen to show after signup, letting the user know their account is pending approval
def pending_approval_view(request):
    return render(request, 'distribution/pending-approval.html')

#This decorator ensures that only logged in users can access the home page. If a user tries to access it without being logged in, they will be redirected to the login page.
@login_required(login_url='/login/')
def home_page(request):
    return render(request, 'distribution/home_page.html')

