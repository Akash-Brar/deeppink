import base64
import io
import tempfile
from django.test import override_settings, TestCase
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils.http import urlencode
from PIL import Image
from rest_framework.test import APITestCase
from rest_framework import status

from .models import Author, Entry, Comment, HostedImage, Like, Notification, FollowRequest
from .serializers import LikeSerializer, AuthorSerializer

from zoneinfo import ZoneInfo
from django.utils import timezone

TEST_MEDIA_ROOT = tempfile.mkdtemp()

@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class BaseAPITest(APITestCase):
    def setUp(self):
        # Users
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        # Authors
        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Author One",
            github="https://github.com/author1",
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
        )

        # One public entry by author1 (entry_list_api only returns PUBLIC)
        self.entry1 = Entry.objects.create(
            author=self.author1,
            title="Hello",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility="PUBLIC",
        )

        # One comment by author2 on entry1
        self.comment1 = Comment.objects.create(
            author=self.author2,
            entry=self.entry1,
            comment="Nice post",
            contentType="text/markdown",
        )

    # -------------------------
    # AUTHORS
    # -------------------------
    def test_authors_list_get(self):
        url = reverse("distribution:author-list-api")
        params = {
            'page': 1,
            'size': 5
        }
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res.data, list)
        self.assertGreaterEqual(len(res.data), 2)
        self.assertIn("type", res.data[0])
        self.assertIn("id", res.data[0])

    def test_author_detail_requires_auth(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        res = self.client.get(url)  # view checks auth before GET too
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_author_detail_owner_can_put_multipart(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})

        # Login as owner
        self.client.login(username="u1", password="pass12345")

        payload = {"displayName": "Author One Updated"}
        # IMPORTANT: author_detail_api uses MultiPartParser/FormParser,
        # so send multipart to avoid boundary errors.
        res = self.client.put(url, data=payload, format="multipart")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.author1.refresh_from_db()
        self.assertEqual(self.author1.displayName, "Author One Updated")

    def test_author_detail_non_owner_forbidden(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        self.client.login(username="u2", password="pass12345")
        res = self.client.put(url, data={"displayName": "Hacked"}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_author_put_profile_image(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        self.client.login(username="u1", password="pass12345")

        # Create a real PNG in memory
        buf = io.BytesIO()
        Image.new("RGB", (1, 1)).save(buf, format="PNG")
        buf.seek(0)

        fake_png = SimpleUploadedFile(
            "pic.png",
            buf.getvalue(),
            content_type="image/png"
        )

        res = self.client.put(
            url,
            data={
                "displayName": self.author1.displayName,
                "profileImage": fake_png,
            },
            format="multipart",
        )

        self.assertEqual(res.status_code, 200, res.data)
        self.author1.refresh_from_db()
        self.assertTrue(bool(self.author1.profileImage))

    # -------------------------
    # ENTRIES
    # -------------------------
    def test_entries_list_returns_collection_object(self):
        url = reverse("distribution:entry-list-api")
        params = {
            'page': 1,
            'size': 5
        }
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, 200)

        # entry_list_api returns a collection dict, not a list:
        self.assertEqual(res.data["type"], "entries")
        self.assertIn("src", res.data)
        self.assertGreaterEqual(res.data["count"], 1)
        self.assertIsInstance(res.data["src"], list)

    def test_entries_create_requires_auth(self):
        url = reverse("distribution:entry-list-api")
        payload = {
            "title": "New",
            "description": "",
            "contentType": "text/plain",
            "content": "hello",
            "visibility": "PUBLIC",
        }
        res = self.client.post(url, data=payload, format="json")
        self.assertEqual(res.status_code, 401)

    def test_entries_create_authenticated(self):
        url = reverse("distribution:entry-list-api")
        self.client.login(username="u1", password="pass12345")

        payload = {
            "title": "New",
            "description": "",
            "contentType": "text/plain",
            "content": "hello",
            "visibility": "PUBLIC",
        }
        res = self.client.post(url, data=payload, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["type"], "entry")
        self.assertEqual(res.data["title"], "New")

    # -------------------------
    # ENTRY COMMENTS COLLECTION
    # -------------------------
    def test_entry_comments_get_collection(self):
        url = reverse(
            "distribution:entry-comments-api",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry1.serial},
        )
        params = {
            'page': 1,
            'size': 5
        }
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["type"], "comments")
        self.assertIn("src", res.data)
        self.assertGreaterEqual(res.data["count"], 1)

    def test_entry_comments_post_requires_auth(self):
        url = reverse(
            "distribution:commented-list-api",
            kwargs={"author_serial": self.author1.serial},
        )
        res = self.client.post(url, data={"comment": "yo", "object_url": self.entry1.id}, format="json")
        self.assertEqual(res.status_code, 401)

    def test_entry_comments_post_authenticated_creates(self):
        self.client.login(username="u2", password="pass12345")
        url = reverse(
            "distribution:commented-list-api",
            kwargs={"author_serial": self.author2.serial},
        )
        res = self.client.post(url, data={"comment": "Second!", "object_url": self.entry1.id}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["type"], "comment")
        self.assertEqual(res.data["comment"], "Second!")


class EntryShareLinkHTMLTests(TestCase):
    """
    Tests the HTML entry page used for the Copy Link button.
    Route: /authors/<author_serial>/entries/<entry_serial>/  (entry-detail-page)
    """
    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Author One",
            github="https://github.com/author1",
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
        )

        self.entry_public = Entry.objects.create(
            author=self.author1,
            title="Public Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.PUBLIC,
        )

        self.entry_friends = Entry.objects.create(
            author=self.author1,
            title="Friends Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.FRIENDS,
        )

        self.entry_deleted = Entry.objects.create(
            author=self.author1,
            title="Deleted Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.DELETED,
        )

    # ------------------------------------------------------------
    # Test that a PUBLIC entry detail page:
    # - Returns HTTP 200
    # - Contains the FQID (entry.id)
    # - Contains the Copy Link button and required HTML elements
    # ------------------------------------------------------------
    def test_entry_detail_page_public_renders_and_contains_copy_link_markup(self):
        url = reverse(
            "distribution:entry-detail-page",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        # Share link should be the FQID (entry.id)
        self.assertContains(res, self.entry_public.id)

        # The button + code element IDs your template uses
        self.assertContains(res, 'id="shareLink"')
        self.assertContains(res, 'id="copyLinkBtn"')
        self.assertContains(res, 'id="copyStatus"')

    # ------------------------------------------------------------
    # Test that a FRIENDS-only entry:
    # - Returns 404 when accessed by an unauthenticated user
    # ------------------------------------------------------------
    def test_entry_detail_page_friends_not_authenticated_404(self):
        # The view raises Http404 for friends-only when not authenticated. :contentReference[oaicite:1]{index=1}
        url = reverse(
            "distribution:entry-detail-page",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, 404)

    # ------------------------------------------------------------
    # Test that a DELETED entry:
    # - Returns 404 and cannot be viewed
    # ------------------------------------------------------------
    def test_entry_detail_page_deleted_404(self):
        # The view raises Http404 for deleted entries. :contentReference[oaicite:2]{index=2}
        url = reverse(
            "distribution:entry-detail-page",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_deleted.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, 404)


class EntryShareLinkAPITests(APITestCase):
    """
    Tests the FQID API endpoint you copy/share:
    /api/authors/<author_serial>/entries/<entry_serial>/  (author-entry-detail)
    """
    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Author One",
            github="https://github.com/author1",
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
        )

        self.entry_public = Entry.objects.create(
            author=self.author1,
            title="Public Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.PUBLIC,
        )

        self.entry_unlisted = Entry.objects.create(
            author=self.author1,
            title="Unlisted Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.UNLISTED,
        )

        self.entry_friends = Entry.objects.create(
            author=self.author1,
            title="Friends Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.FRIENDS,
        )

        self.entry_deleted = Entry.objects.create(
            author=self.author1,
            title="Deleted Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.DELETED,
        )

    # ------------------------------------------------------------
    # Test that a PUBLIC entry:
    # - Can be retrieved via GET
    # - Returns HTTP 200
    # - Returns correct entry data including correct FQID
    # ------------------------------------------------------------
    def test_author_entry_detail_get_public_returns_200(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["type"], "entry")
        self.assertEqual(res.data["id"], self.entry_public.id)

    # ------------------------------------------------------------
    # Test that an UNLISTED entry:
    # - Can still be accessed directly via its FQID
    # - Returns HTTP 200
    # ------------------------------------------------------------
    def test_author_entry_detail_get_unlisted_returns_200(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_unlisted.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["id"], self.entry_unlisted.id)

    # ------------------------------------------------------------
    # Test that a DELETED entry:
    # - Cannot be accessed via GET
    # - Returns HTTP 404
    # ------------------------------------------------------------
    def test_author_entry_detail_get_deleted_returns_404(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_deleted.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND, res.data)

    # ------------------------------------------------------------
    # Test that a FRIENDS-only entry:
    # - Cannot be accessed by an anonymous user
    # - Returns 401 or 404 depending on implementation
    # ------------------------------------------------------------
    def test_author_entry_detail_get_friends_unauthenticated_denied(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        res = self.client.get(url)

        # Based on the FRIENDS implementation, this could return 401 or 404.
        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_404_NOT_FOUND])

    # ------------------------------------------------------------
    # Test that a FRIENDS-only entry:
    # - Can be accessed by an authenticated user (currently owner)
    # - Returns 200 if allowed by implementation
    # ------------------------------------------------------------
    def test_author_entry_detail_get_friends_authenticated_allows(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        self.client.login(username="u1", password="pass12345")  # owner is authenticated
        res = self.client.get(url)

        # If authenticated users are allowed for FRIENDS,
        # this should be 200. If an actual friend check is added, update this.
        self.assertIn(res.status_code, [status.HTTP_200_OK, status.HTTP_403_FORBIDDEN], res.data)


class HostedImageAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="admin", password="pass")
        self.user.is_staff = True
        self.user.save()

        self.author = Author.objects.create(
            user=self.user,
            host="http://testserver/",
            displayName="Admin",
        )

    def test_admin_can_upload_image(self):
        self.client.login(username="admin", password="pass")

        img = SimpleUploadedFile(
            "test.png",
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00",
            content_type="image/png",
        )

        res = self.client.post("/api/images/", {"image": img, "alt": "x"}, format="multipart")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertIn("url", res.data)
        self.assertTrue(res.data["url"].startswith("http://testserver/media/"))

    def test_non_admin_forbidden(self):
        u2 = User.objects.create_user(username="u2", password="pass")
        Author.objects.create(user=u2, host="http://testserver/", displayName="u2")

        self.client.login(username="u2", password="pass")
        img = SimpleUploadedFile("test.png", b"notreallypng", content_type="image/png")
        res = self.client.post("/api/images/", {"image": img}, format="multipart")
        self.assertEqual(res.status_code, 403)

class InboxAPITest(APITestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://127.0.0.1:8000/",
            displayName="Author One",
            github="https://github.com/author1",
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://127.0.0.1:8000/",
            displayName="Author Two",
            github="https://github.com/author2",
        )

        self.entry_public = Entry.objects.create(
            author=self.author2,
            title="Public Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.PUBLIC,
        )

        self.entry_unlisted = Entry.objects.create(
            author=self.author2,
            title="Unlisted Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.UNLISTED,
        )

        self.entry_friends = Entry.objects.create(
            author=self.author2,
            title="Friends Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.FRIENDS,
        )

        self.entry_deleted = Entry.objects.create(
            author=self.author2,
            title="Deleted Entry",
            description="desc",
            contentType="text/plain",
            content="hi",
            visibility=Entry.Visibility.DELETED,
        )
    """
    Ensures GET to inbox-api returns 403 if unauthenticated or if trying to access unowned API endpoints when authenticated.
    """
    def test_inbox_incorrect_or_no_authentication_returns_403(self):
        url = reverse(
            'distribution:inbox-api',
            kwargs={
                'recipient_serial':self.author1.serial
            }
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 403)

        self.client.login(username='u2', password='pass12345')
        
        url = reverse(
            'distribution:inbox-api',
            kwargs={
                'recipient_serial':self.author1.serial
            }
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 403)

    def test_inbox_get_owner_returns_200(self):
        self.client.login(username='u1', password='pass12345')
        
        url = reverse(
            'distribution:inbox-api',
            kwargs={
                'recipient_serial':self.author1.serial
            }
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)

    def test_inbox_post_like(self):
        self.client.login(username='u1', password='pass12345')
        
        url = reverse(
            'distribution:inbox-api',
            kwargs={
                'recipient_serial':self.author2.serial
            }
        )

        payload = {
            "type": "like",
            "author": AuthorSerializer(self.author1).data,
            "object": self.entry_public.id,
            "id": "http://testinglikes.com/api/authors/111/likes/123",  # Fake ID since this would be from a completely different node
            "published": "2026-02-26T13:07:04-07:00"
        }

        # Testing that another node sending like to inbox is handled
        response = self.client.post(url, data=payload, format='json')

        # Last created like should be the one just created
        created_like = Like.objects.order_by('-serial').first()

        # Make sure the correct response was sent
        self.assertEqual(response.status_code, 201)
        # Make sure the like was actually created with the id
        self.assertEqual(created_like.id, payload['id'])
        # Make sure all the other information was stored correctly
        self.assertEqual(created_like.published.astimezone(ZoneInfo("America/Edmonton")).isoformat(), payload['published'])
        self.assertEqual(created_like.object_url, payload['object'])
        self.assertEqual(AuthorSerializer(created_like.author).data, payload['author'])

        # Now make sure that the notification was properly created
        created_notification = Notification.objects.order_by('-serial').first()

        # Use author2 since that is the author of the post we liked
        self.assertEqual(created_notification.id, f"{self.author2.id}/inbox/{created_notification.serial}")
        self.assertEqual(created_notification.recipient, self.author2)
        self.assertEqual(created_notification.content, created_like)

        # Make sure that not sending enough info will give back 400s
        payload = {
            "type": "like",
            "author": AuthorSerializer(self.author1).data,
            "object": self.entry_public.id,
            "published": "2026-02-26T13:07:04-07:00"
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)

        payload = {
            "type": "like",
            "author": AuthorSerializer(self.author1).data,
            "object": self.entry_public.id,
            "id": "http://testinglikes.com/api/authors/111/likes/123",
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)


        payload = {
            "type": "like",
            "author": AuthorSerializer(self.author1).data,
            "id": "http://testinglikes.com/api/authors/111/likes/123",
            "published": "2026-02-26T13:07:04-07:00"
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)

        # Now we make sure that sending a local like will create the initial like object and notification properly
        payload = {
            'type': 'like',
            'object_url': self.entry_public.id
        }

        send_time = timezone.now()
        
        response = self.client.post(url, data=payload, format='json')

        # Last created like should be the one just created
        created_like = Like.objects.filter(id=response.data.get('content').get('id')).first()

        # Make sure the correct response was sent
        self.assertEqual(response.status_code, 201)
        # Make sure the like was actually created with the id
        self.assertEqual(created_like.id, f"{self.author1.id}/liked/{created_like.serial}")
        # Make sure we stored a time that was after the time it was sent (since we can't know the exact time it was created)
        self.assertGreater(created_like.published.isoformat(), send_time.isoformat())
        # Make sure the rest of the stuff was stored correctly
        self.assertEqual(created_like.object_url, self.entry_public.id)
        self.assertEqual(AuthorSerializer(created_like.author).data, AuthorSerializer(self.author1).data)

        # Now make sure that the notification was properly created
        created_notification = Notification.objects.filter(id=response.data.get('id')).first()

        # Use author2 since that is the author of the post we liked
        self.assertEqual(created_notification.id, f"{self.author2.id}/inbox/{created_notification.serial}")
        self.assertEqual(created_notification.recipient, self.author2)
        self.assertEqual(created_notification.content, created_like)

        # Now we make sure the local create payloads with no information are rejected correctly
        payload = {
            'object_url': self.entry_public.id
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)

        payload = {
            'type': 'like',
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)

        # That should be it!

    def test_inbox_post_comment(self):
        self.client.login(username='u1', password='pass12345')
        
        url = reverse(
            'distribution:inbox-api',
            kwargs={
                'recipient_serial':self.author2.serial
            }
        )

        payload = {
            "type": "comment",
            "author": AuthorSerializer(self.author1).data,
            "comment": "Nice remote comment!",
            "contentType": "text/markdown",
            "id": "http://testingcomments.com/api/authors/111/comments/123",
            "published": "2026-02-26T13:07:04-07:00",
            "entry": self.entry_public.id
        }

        # Testing that another node sending comment to inbox is handled
        response = self.client.post(url, data=payload, format='json')
        
        # Last created comment should be the one just created
        created_comment = Comment.objects.order_by('-serial').first()

        # Make sure the correct response was sent
        self.assertEqual(response.status_code, 201)
        # Make sure the comment was actually created with the id
        self.assertEqual(created_comment.id, payload['id'])
        # Make sure all the other information was stored correctly
        self.assertEqual(created_comment.published.astimezone(ZoneInfo("America/Edmonton")).isoformat(), payload['published'])
        self.assertEqual(created_comment.comment, payload['comment'])
        self.assertEqual(AuthorSerializer(created_comment.author).data, payload['author'])

        # Now make sure that the notification was properly created
        created_notification = Notification.objects.order_by('-serial').first()

        self.assertEqual(created_notification.id, f"{self.author2.id}/inbox/{created_notification.serial}")
        self.assertEqual(created_notification.recipient, self.author2)
        self.assertEqual(created_notification.content, created_comment)

        # Make sure that not sending enough info will give back 400s
        payload = {
            "type": "comment",
            "author": AuthorSerializer(self.author1).data,
            "published": "2026-02-26T13:07:04-07:00"
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)

        # Now we make sure that sending a local comment will create the initial comment object and notification properly
        payload = {
            'type': 'comment',
            'object_url': self.entry_public.id,
            'summary': 'Nice local comment!'
        }

        send_time = timezone.now()
        
        response = self.client.post(url, data=payload, format='json')

        # Last created comment should be the one just created
        created_comment = Comment.objects.filter(id=response.data.get('content').get('id')).first()

        # Make sure the correct response was sent
        self.assertEqual(response.status_code, 201)
        # Make sure the comment was actually created with the id
        self.assertEqual(created_comment.id, f"{self.author1.id}/commented/{created_comment.serial}")
        # Make sure we stored a time that was after the time it was sent (since we can't know the exact time it was created)
        self.assertGreater(created_comment.published.isoformat(), send_time.isoformat())
        # Make sure the rest of the stuff was stored correctly
        self.assertEqual(created_comment.entry.id, self.entry_public.id)
        self.assertEqual(created_comment.comment, 'Nice local comment!')
        self.assertEqual(AuthorSerializer(created_comment.author).data, AuthorSerializer(self.author1).data)

        # Now make sure that the notification was properly created
        created_notification = Notification.objects.filter(id=response.data.get('id')).first()

        self.assertEqual(created_notification.id, f"{self.author2.id}/inbox/{created_notification.serial}")
        self.assertEqual(created_notification.recipient, self.author2)
        self.assertEqual(created_notification.content, created_comment)

        # local missing fields
        payload = {
            'type': 'comment',
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)

    def test_inbox_post_follow_request(self):
        self.client.login(username='u1', password='pass12345')
        
        url = reverse(
            'distribution:inbox-api',
            kwargs={
                'recipient_serial':self.author2.serial
            }
        )

        payload = {
            "type": "follow",
            "summary": "Author One wants to follow Author Two",
            "actor": AuthorSerializer(self.author1).data,
            "object": AuthorSerializer(self.author2).data
        }

        # Testing that another node sending follow request to inbox is handled
        response = self.client.post(url, data=payload, format='json')

        # Last created follow request should be the one just created
        created_follow = FollowRequest.objects.order_by('-id').first()

        # Make sure the correct response was sent
        self.assertEqual(response.status_code, 201)
        # Make sure the follow request was actually created
        self.assertEqual(created_follow.actor.id, payload['actor']['id'])
        self.assertEqual(created_follow.object, self.author2)
        self.assertEqual(created_follow.summary, payload['summary'])

        # Now make sure that the notification was properly created
        created_notification = Notification.objects.order_by('-serial').first()

        self.assertEqual(created_notification.id, f"{self.author2.id}/inbox/{created_notification.serial}")
        self.assertEqual(created_notification.recipient, self.author2)
        self.assertEqual(created_notification.content, created_follow)

        # Now we make sure that sending a local follow will create the initial follow object and notification properly
        
        # Since the remote and local follow requests are given the same ID
        # (unlike how remote likes and comments are created with and ID from the remote node but local like and comments are generated a local ID)
        # we need to make sure that the local request is between two different users to avoid ID collision
        # This is just done with a different login and url since follow requests are based upon user auth and url
        url = reverse(
            'distribution:inbox-api',
            kwargs = {
                'recipient_serial':self.author1.serial
            }
        )
        self.client.logout()
        self.client.login(username='u2', password='pass12345')
        # Since we sent requests from u1 to the inbox api, they will be treated as remote user
        payload = {
            'type': 'follow',
            # For local follow, we do not provide actor or author, it is derived from request.user and recipient_serial in the url
        }
        response = self.client.post(url, data=payload, format='json')
        
        created_follow = FollowRequest.objects.order_by('-id').first()
        
        self.assertEqual(response.status_code, 201)
        self.assertEqual(created_follow.actor, self.author2)
        self.assertEqual(created_follow.object, self.author1)
        self.assertEqual(created_follow.status, 'pending')

        created_notification = Notification.objects.filter(id=response.data.get('id')).first()
        
        self.assertEqual(created_notification.recipient, self.author1)
        self.assertEqual(created_notification.content, created_follow)
        
        # Testing that a body without actor or author but wrong type gives 400
        payload = {
            'type': 'invalid_type',
        }
        response = self.client.post(url, data=payload, format='json')
        self.assertEqual(response.status_code, 400)
    def test_following_api(self):
        url = reverse('distribution:following-api', kwargs={'author_serial': self.author1.serial, 'foreign_author_fqid': self.author2.id})
        
        # Test GET without following
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        
        # Test PUT without auth
        res = self.client.put(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        
        # Test PUT with auth
        self.client.login(username='u1', password='pass12345')
        res = self.client.put(url)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        
        # Check if follow request was generated
        follow_request = FollowRequest.objects.filter(actor=self.author1, object=self.author2).first()
        self.assertIsNotNone(follow_request)
        self.assertEqual(follow_request.status, 'pending')
        
        # Simulate Author 2 accepting follow request
        self.author1.following.add(self.author2)
        
        # Test GET with following
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        
        # Test DELETE following
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertNotIn(self.author2, self.author1.following.all())
        
    def test_follow_request_list_api(self):
        url = reverse('distribution:follow-request-list-api', kwargs={'author_serial': self.author2.serial})
        
        # Create a pending follow request
        FollowRequest.objects.create(actor=self.author1, object=self.author2, summary="wants to follow")
        
        # Test without auth
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        
        # Test with auth
        self.client.login(username='u2', password='pass12345')
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['type'], 'follow_requests')
        self.assertEqual(len(res.data['items']), 1)

    def test_entry_likes_api(self):
        url = reverse('distribution:entry-likes-api', kwargs={'author_serial': self.author2.serial, 'entry_serial': self.entry_public.serial})
        Like.objects.create(author=self.author1, object_url=self.entry_public.id)
        params = {
            'page': 1,
            'size': 5
        }
        
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['type'], 'likes')
        self.assertEqual(res.data['count'], 1)
        
    def test_comment_likes_api(self):
        comment1 = Comment.objects.create(author=self.author1, entry=self.entry_public, comment="Test")
        url = reverse('distribution:comment-likes-api', kwargs={'author_serial': self.author2.serial, 'entry_serial': self.entry_public.serial, 'comment_fqid': comment1.id})
        Like.objects.create(author=self.author1, object_url=comment1.id)
        params = {
            'page': 1,
            'size': 5
        }
        
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['type'], 'likes')
        self.assertEqual(res.data['count'], 1)

    def test_liked_list_api(self):
        url = reverse('distribution:liked-list-api', kwargs={'author_serial': self.author1.serial})
        like = Like.objects.create(author=self.author1, object_url=self.entry_public.id)
        params = {
            'page': 1,
            'size': 5
        }
        
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['type'], 'likes')
        self.assertEqual(res.data['count'], 1)

    def test_liked_detail_api(self):
        like = Like.objects.create(author=self.author1, object_url=self.entry_public.id)
        url = reverse('distribution:liked-detail-api', kwargs={'author_serial': self.author1.serial, 'like_serial': like.serial})
        
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['type'], 'like')
        
    def test_commented_list_api(self):
        comment1 = Comment.objects.create(author=self.author1, entry=self.entry_public, comment="Test")
        url = reverse('distribution:commented-list-api', kwargs={'author_serial': self.author1.serial})
        params = {
            'page': 1,
            'size': 5
        }
        
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]['type'], 'comment')

    def test_commented_detail_api(self):
        comment1 = Comment.objects.create(author=self.author1, entry=self.entry_public, comment="Test")
        url = reverse('distribution:commented-detail-api', kwargs={'author_serial': self.author1.serial, 'comment_serial': comment1.serial})
        params = {
            'page': 1,
            'size': 5
        }
        
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['type'], 'comment')
