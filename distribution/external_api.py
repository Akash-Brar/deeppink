#for external api stuff -> Github entries, and potentially more in the future
import requests
from .classes.models import Entry

def sync_github_activity(author):
    """
    Fetches the latest public events from an author's GitHub and saves them as public Entries in the database.
    The docs are here: https://docs.github.com/en/rest/activity/events?apiVersion=2022-11-28
    author - the author object to get the public activity for. from distribution_author model
    here is an example response:
    [
  {
    "id": "22249084947",
    "type": "WatchEvent",
    "actor": {
      "id": 583231,
      "login": "octocat",
      "display_login": "octocat",
      "gravatar_id": "",
      "url": "https://api.github.com/users/octocat",
      "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4"
    },
    "repo": {
      "id": 1296269,
      "name": "octocat/Hello-World",
      "url": "https://api.github.com/repos/octocat/Hello-World"
    },
    "payload": {
      "action": "started"
    },
    "public": true,
    "created_at": "2022-06-09T12:47:28Z"
  },
  {
    "id": "22249084964",
    "type": "PushEvent",
    "actor": {
      "id": 583231,
      "login": "octocat",
      "display_login": "octocat",
      "gravatar_id": "",
      "url": "https://api.github.com/users/octocat",
      "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4"
    },
    "repo": {
      "id": 1296269,
      "name": "octocat/Hello-World",
      "url": "https://api.github.com/repos/octocat/Hello-World"
    },
    "payload": {
      "repository_id": 1296269,
      "push_id": 10115855396,
      "ref": "refs/heads/master",
      "head": "7a8f3ac80e2ad2f6842cb86f576d4bfe2c03e300",
      "before": "883efe034920928c47fe18598c01249d1a9fdabd"
    },
    "public": false,
    "created_at": "2022-06-07T07:50:26Z"
  }
]
    """


    if not author.github:
        return

    # gotta extract just the username from the URL so for example https://github.com/ethancarter7 -> ethancarter7)
    clean_url = author.github.rstrip('/')
    username = clean_url.split('/')[-1]

    api_url = f"https://api.github.com/users/{username}/events"
    
    try:
        response = requests.get(api_url, timeout=5)
        
        if response.status_code != 200:
            return
            
        events = response.json()
        
    except requests.RequestException:
        return

    # Going through each event and creating a new database entry for it. If it is public only
    for event in events:
        if not event.get('public', False):
            continue

        github_id = event.get('id')
        
        if Entry.objects.filter(github_id=github_id).exists(): # making sure its not already there which is important
            continue  
            
        event_type = event.get('type', 'Event')
        repo_name = event.get('repo', {}).get('name', 'a repository')
        github_time = event.get('created_at')
        
        if event_type == "PushEvent":
            title = f"Pushed new code to {repo_name}"
            content = "I just pushed some new commits to a repository"
        elif event_type == "WatchEvent":
            title = f"Starred the repository: {repo_name}"
            content = f"I just gave a star to {repo_name} on GitHub."
        elif event_type == "CreateEvent":
            title = f"Created something new in {repo_name}"
            content = "I just created a new branch or repo"
        else:
            title = f"GitHub Activity: {event_type}"
            content = f"Generated a {event_type} in {repo_name}."

        Entry.objects.create(
            author=author,
            title=title,
            description="Automated GitHub entry",
            contentType=Entry.ContentType.PLAIN,
            content=content,
            visibility=Entry.Visibility.PUBLIC,
            github_id=github_id,
            published=github_time
        )