[![Review Assignment Due Date](https://classroom.github.com/assets/deadline-readme-button-22041afd0340ce965d47ae6ef1cefeee28c7c493a6346c4f15d667ab976d596c.svg)](https://classroom.github.com/a/bRZK9dqv)

# CMPUT404 - Social Distribution

A distributed social networking platform inspired by ActivityPub. Authors can create entries, follow each other, and share content across nodes.

See [the project spec](https://uofa-cmput404.github.io/general/project.html) for a full description.

---

## Team Members

| # | Name | Contributions |
|---|------|---------------|
| 1 | Ethan Carter | Models (including documentation), GitHub API for entries, XSS and CSP security, database indexing, storyboard and overall management|
| 2 | Akash Brar | Serializers, API for author and entries. Profile editing, CommonMark, Markdown Images, Admin Hosting Images |
| 3 | Daniel Zhong | Creating, editing, deleting entries, - API and UI, displaying images |
| 4 | Layne Pitman | Following/Followers (accept/reject UI + API), Inbox (UI + API + RemoteNode + Models), Notifications (API + UI + Models), Comments (UI + API + Models), Likes (UI + API + Models), Utils (send/serialize), Git management, base.html, style.css, components.js, Entire Remote Node API, API Spec Compliance, Content Visibility Enforcement |
| 5 | Vatsal Jain | Stream feed with privacy filtering (UI + logic), Entry detail view with direct URL access, Project Backlog |

---

## API Documentation

Interactive API documentation is available via Swagger UI at:
```
/api/docs/
```

---

## Local UI Endpoints

| Endpoint | Description | Auth Required |
|----------|-------------|---------------|
| `GET /stream/` | Main feed - public entries for everyone, personalized for logged-in users | No |
| `GET /my-entries/` | View, edit, and delete your own entries | Yes |
| `GET /entries/create/` | Create a new entry | Yes |
| `GET /authors/<serial>/entries/<serial>/` | View a single entry by direct URL | Depends on visibility |
| `GET /authors/<serial>/entries/<serial>/edit/` | Edit an existing entry | Yes (owner only) |
| `GET /authors/<serial>/entries/<serial>/delete/` | Delete an entry (soft delete) | Yes (owner only) |

---

## Running Locally
```bash
git clone https://github.com/uofa-cmput404/w26-socialdistribution-project-deeppink.git
cd w26-socialdistribution-project-deeppink
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

---

## License

Apache License 2.0

---

## References

- https://medium.com/@colinatjku/customizing-django-usercreationform-create-users-via-signup-8a9e4190e7ef
- https://docs.djangoproject.com/en/6.0/topics/auth/default/
- https://medium.com/@aymanfekri/supercharge-your-django-app-with-uuids-b97eeb7cc5c6
- https://drf-spectacular.readthedocs.io/en/latest/customization.html

## Testing
- https://w26-socialdistribution-ethan-893470ca888f.herokuapp.com/login/
- Username: RanyTest
- PW: testing$
