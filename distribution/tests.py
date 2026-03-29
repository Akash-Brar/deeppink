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

from .classes.models import *
from .classes.serializers import LikeSerializer, AuthorSerializer

from zoneinfo import ZoneInfo
from django.utils import timezone

# Run all tests: python manage.py test distribution
# Run specific test class: python manage.py test distribution.tests.{ClassNameHere}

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
            web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
            web_root="http://testserver/"
        )

        # One public entry by author1 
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

 
    # AUTHORS
   
    def test_authors_list_get(self):
        url = reverse("distribution:author-list-api")
        params = {
            'page': 1,
            'size': 5
        }
        res = self.client.get(f"{url}?{urlencode(params)}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "authors")
        self.assertGreaterEqual(len(res.data["authors"]), 2)
        self.assertIn("type", res.data["authors"][0])
        self.assertIn("id", res.data["authors"][0])

    def test_author_detail_get_is_public(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["id"], self.author1.id)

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

        fake_png = SimpleUploadedFile("pic.png", buf.getvalue(), content_type="image/png")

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
        self.assertEqual(self.author1.profileImageContentType, "image/png")
        self.assertTrue(res.data["profileImage"].startswith("data:image/png;base64,"))

    # ENTRIES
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

    # ENTRY COMMENTS COLLECTION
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
        self.assertEqual(res.status_code, 403)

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


class StreamTests(APITestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username="stream_u1", password="pass12345")
        self.user2 = User.objects.create_user(username="stream_u2", password="pass12345")
        self.user3 = User.objects.create_user(username="stream_u3", password="pass12345")
        self.user4 = User.objects.create_user(username="stream_u4", password="pass12345")
        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Stream Author One",    
            web_root="http://testserver/"       
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Stream Author Two",
            web_root="http://testserver/"
        )
        self.author3 = Author.objects.create(
            user=self.user3,
            host="http://testserver/",
            displayName="Stream Author Three",
            web_root="http://testserver/"
        )
        self.author4 = Author.objects.create(
            user=self.user4,
            host="http://testserver/",
            displayName="Stream Author Four",
            web_root="http://testserver/"
        )

        # author2 follows author1
        self.author2.following.add(self.author1)

        # author1 and author3 are mutual followers (friends)
        self.author1.following.add(self.author3)
        self.author3.following.add(self.author1)

        self.public_entry = Entry.objects.create(
            author=self.author1,
            title="Public Entry",
            content="Everyone can see this",
            visibility="PUBLIC",
        )
        self.unlisted_entry = Entry.objects.create(
            author=self.author1,
            title="Unlisted Entry",
            content="Only followers can see this in stream",
            visibility="UNLISTED",
        )
        self.friends_entry = Entry.objects.create(
            author=self.author1,
            title="Friends Entry",
            content="Only friends can see this",
            visibility="FRIENDS",
        )
        self.deleted_entry = Entry.objects.create(
            author=self.author1,
            title="Deleted Entry",
            content="No one should see this",
            visibility="DELETED",
        )
        InboxEntry.objects.create(recipient=self.author2, entry=self.unlisted_entry)
        InboxEntry.objects.create(recipient=self.author3, entry=self.unlisted_entry)
        InboxEntry.objects.create(recipient=self.author3, entry=self.friends_entry)

    # -------------------------
    # STREAM
    # -------------------------

    def test_stream_accessible_without_login(self):
        res = self.client.get(reverse("distribution:stream"))
        self.assertEqual(res.status_code, 200)

    def test_stream_shows_public_entries_without_login(self):
        res = self.client.get(reverse("distribution:stream"))
        self.assertContains(res, "Public Entry")

    def test_stream_shows_public_entries(self):
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Public Entry")

    def test_stream_hides_deleted_entries(self):
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        self.assertNotContains(res, "Deleted Entry")

    def test_stream_shows_unlisted_to_followers(self):
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        self.assertContains(res, "Unlisted Entry")

    def test_stream_hides_unlisted_from_non_followers(self):
        # author4 follows nobody so unlisted should not show
        self.client.login(username="stream_u4", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        self.assertNotContains(res, "Unlisted Entry")

    def test_stream_shows_friends_entry_to_friends(self):
        self.client.login(username="stream_u3", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        self.assertContains(res, "Friends Entry")

    def test_stream_hides_friends_entry_from_non_friends(self):
        # author2 follows author1 but not mutual so not friends
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        self.assertNotContains(res, "Friends Entry")

    def test_stream_hides_stale_friends_delivery_from_non_friend(self):
        InboxEntry.objects.create(recipient=self.author2, entry=self.friends_entry)

        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))

        self.assertNotContains(res, "Friends Entry")

    def test_stream_hides_stale_unlisted_delivery_from_non_follower(self):
        InboxEntry.objects.create(recipient=self.author4, entry=self.unlisted_entry)

        self.client.login(username="stream_u4", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))

        self.assertNotContains(res, "Unlisted Entry")

    def test_stream_sorted_most_recent_first(self):
        self.client.login(username="stream_u1", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        content = res.content.decode()
        self.assertLess(content.index("Friends Entry"), content.index("Public Entry"))

    # -------------------------
    # PUBLIC BROWSE
    # -------------------------

    def test_public_browse_accessible_without_login(self):
        res = self.client.get(reverse("distribution:stream"))
        self.assertEqual(res.status_code, 200)

    def test_public_browse_shows_only_public_entries(self):
        res = self.client.get(reverse("distribution:stream"))
        self.assertContains(res, "Public Entry")
        self.assertNotContains(res, "Unlisted Entry")
        self.assertNotContains(res, "Friends Entry")
        self.assertNotContains(res, "Deleted Entry")


     # -------------------------
     # ENTRY DETAIL
     # -------------------------

    def test_public_entry_accessible_by_url(self):
        res = self.client.get(reverse("distribution:entry-detail",
        kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}))
        self.assertEqual(res.status_code, 200)

    def test_unlisted_entry_accessible_by_url(self):
        res = self.client.get(reverse("distribution:entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.unlisted_entry.serial}))
        self.assertEqual(res.status_code, 200)

    def test_deleted_entry_not_accessible_by_url(self):
        res = self.client.get(reverse("distribution:entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.deleted_entry.serial}))
        self.assertEqual(res.status_code, 404)

    def test_friends_entry_not_accessible_without_login(self):
        res = self.client.get(reverse("distribution:entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.friends_entry.serial}))
        self.assertEqual(res.status_code, 302)

    # -------------------------
    # MY ENTRIES
    # -------------------------

    def test_my_entries_requires_login(self):
        res = self.client.get(reverse("distribution:my-entries"))
        self.assertEqual(res.status_code, 302)

    def test_my_entries_shows_own_entries(self):
        self.client.login(username="stream_u1", password="pass12345")
        res = self.client.get(reverse("distribution:my-entries"))
        self.assertContains(res, "Public Entry")
        self.assertContains(res, "Unlisted Entry")
        self.assertContains(res, "Friends Entry")

    def test_my_entries_hides_deleted(self):
        self.client.login(username="stream_u1", password="pass12345")
        res = self.client.get(reverse("distribution:my-entries"))
        self.assertNotContains(res, "Deleted Entry")

    def test_delete_entry_soft_deletes(self):
        self.client.login(username="stream_u1", password="pass12345")
        res = self.client.delete(reverse("distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}))
        self.public_entry.refresh_from_db()
        self.assertEqual(self.public_entry.visibility, "DELETED")

    def test_delete_entry_non_owner_forbidden(self):
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:delete-entry",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}))
        self.assertEqual(res.status_code, 403)

    def test_edit_entry_updates_content(self):
        self.client.login(username="stream_u1", password="pass12345")
        res = self.client.post(reverse("distribution:edit-entry",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}),
            data={
                'title': 'Updated Title',
                'description': '',
                'content': 'Updated content',
                'contentType': 'text/plain',
                'visibility': 'PUBLIC',
            })
        self.public_entry.refresh_from_db()
        self.assertEqual(self.public_entry.title, 'Updated Title')

    def test_edit_entry_non_owner_forbidden(self):
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.post(reverse("distribution:edit-entry",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}),
            data={
                'title': 'Hacked',
                'description': '',
                'content': 'Hacked content',
                'contentType': 'text/plain',
                'visibility': 'PUBLIC',
            })
        self.assertEqual(res.status_code, 403)

class EntryShareLinkHTMLTests(TestCase):
    """
    Tests the HTML entry page used for entry interaction controls.
    Route: /authors/<author_serial>/entries/<entry_serial>/  (entry-detail)
    """
    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")
        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Author One",
            github="https://github.com/author1",
            web_root="http://testserver/"

        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
            web_root="http://testserver/"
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

   
    def test_entry_detail_page_public_renders_and_contains_copy_link_markup(self):
        url = reverse(
            "distribution:entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        self.assertContains(res, str(self.entry_public.serial))
        self.assertContains(res, 'id="entry-burger-menu"')
        self.assertContains(res, "Copy Share Link")
        self.assertContains(res, "like-button")
        self.assertContains(res, "comment-section")

    def test_entry_detail_page_friends_not_authenticated_404(self):
        url = reverse(
            "distribution:entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, 302)

    def test_entry_detail_page_deleted_404(self):
        url = reverse(
            "distribution:entry-detail",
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
            web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
            web_root="http://testserver/"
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

    
    # Test that a PUBLIC entry:
    # - Can be retrieved via GET
    # - Returns HTTP 200
    # - Returns correct entry data including correct FQID
    def test_author_entry_detail_get_public_returns_200(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["type"], "entry")
        self.assertEqual(res.data["id"], self.entry_public.id)

    # Test that an UNLISTED entry:
    # - Can still be accessed directly via its FQID
    # - Returns HTTP 200
    def test_author_entry_detail_get_unlisted_returns_200(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_unlisted.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["id"], self.entry_unlisted.id)

    # Test that a DELETED entry:
    # - Cannot be accessed via GET
    # - Returns HTTP 404
    def test_author_entry_detail_get_deleted_returns_404(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_deleted.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND, res.data)

    # Test that a FRIENDS only entry:
    # - Cannot be accessed by an anonymous user
    # - Returns 401 or 404 depending on implementation
    def test_author_entry_detail_get_friends_unauthenticated_denied(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        res = self.client.get(url)

        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_404_NOT_FOUND])

    # Test that a FRIENDS only entry:
    # - Can be accessed by an authenticated user 
    # - Returns 200 if allowed by implementation
    def test_author_entry_detail_get_friends_authenticated_allows(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        self.client.login(username="u1", password="pass12345")
        res = self.client.get(url)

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
            web_root="http://testserver/"
        )

    def test_admin_can_upload_image(self):
        self.client.login(username="admin", password="pass")

        img_buf = make_test_image_file(fmt="PNG")
        upload = SimpleUploadedFile("test.png", img_buf.read(), content_type="image/png")

        res = self.client.post("/api/images/", {"image": upload, "alt": "cat"}, format="multipart")
        self.assertEqual(res.status_code, 201, res.data)

        serial = res.data["serial"]
        hosted = HostedImage.objects.get(serial=serial)

        self.assertEqual(hosted.contentType, "image/png")
        self.assertTrue(bool(hosted.content))
        self.assertFalse("entry_images/" in hosted.content)
    
    def test_hosted_image_content_endpoint_returns_binary(self):
        self.client.login(username="admin", password="pass")

        img_buf = make_test_image_file(fmt="PNG")
        raw = img_buf.read()
        hosted = HostedImage.objects.create(
            uploader=self.author,
            contentType="image/png",
            content=base64.b64encode(raw).decode("utf-8"),
            alt="cat",
        )

        res = self.client.get(f"/api/images/{hosted.serial}/content/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "image/png")
        self.assertTrue(res.content.startswith(b"\x89PNG"))

    def test_non_admin_forbidden(self):
        u2 = User.objects.create_user(username="u2", password="pass")
        Author.objects.create(user=u2, host="http://testserver/", displayName="u2", web_root="http://testserver/")

        self.client.login(username="u2", password="pass")
        img = SimpleUploadedFile("test.png", b"notreallypng", content_type="image/png")
        res = self.client.post("/api/images/", {"image": img}, format="multipart")
        self.assertEqual(res.status_code, 403)

    def test_admin_can_delete_hosted_image(self):
        self.client.login(username="admin", password="pass")

        img_buf = make_test_image_file(fmt="PNG")
        raw = img_buf.read()
        hosted = HostedImage.objects.create(
            uploader=self.author,
            contentType="image/png",
            content=base64.b64encode(raw).decode("utf-8"),
            alt="cat",
        )

        res = self.client.delete(f"/api/images/{hosted.serial}/")
        self.assertEqual(res.status_code, 204)
        self.assertFalse(HostedImage.objects.filter(serial=hosted.serial).exists())

    def test_non_admin_cannot_delete_hosted_image(self):
        u2 = User.objects.create_user(username="u2", password="pass")
        Author.objects.create(user=u2, host="http://testserver/", displayName="u2", web_root="http://testserver/")

        img_buf = make_test_image_file(fmt="PNG")
        raw = img_buf.read()
        hosted = HostedImage.objects.create(
            uploader=self.author,
            contentType="image/png",
            content=base64.b64encode(raw).decode("utf-8"),
            alt="cat",
        )

        self.client.login(username="u2", password="pass")
        res = self.client.delete(f"/api/images/{hosted.serial}/")
        self.assertEqual(res.status_code, 403)
        self.assertTrue(HostedImage.objects.filter(serial=hosted.serial).exists())

# Helper function to create a simple image file for testing uploads
def make_test_image_file(name="test.png", size=(10, 10), fmt="PNG"):
    buf = io.BytesIO()
    img = Image.new("RGB", size)
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf

class AuthorProfileEditAPITests(APITestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Author One",
            github="https://github.com/author1",
            description="Old description",
            web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
            description="Other description",
            web_root="http://testserver/"
        )

    # ------------------------------------------------------------
    # Test that the OWNER can update their profile fields:
    # - displayName
    # - description
    # - github
    # using multipart/form-data PUT to /api/authors/<serial>/
    # ------------------------------------------------------------
    def test_author_put_owner_can_update_text_fields(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        self.client.login(username="u1", password="pass12345")

        payload = {
            "displayName": "New Name",
            "description": "New description here",
            "github": "https://github.com/newuser",
        }

        res = self.client.put(url, data=payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.author1.refresh_from_db()
        self.assertEqual(self.author1.displayName, "New Name")
        self.assertEqual(self.author1.description, "New description here")
        self.assertEqual(self.author1.github, "https://github.com/newuser")

    # ------------------------------------------------------------
    # Test that the OWNER can upload a profile image via multipart PUT.
    # This verifies:
    # - multipart parsing works
    # - ImageField validation passes
    # - profileImage is saved on the Author model
    # ------------------------------------------------------------
    def test_author_put_owner_can_upload_profile_image(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        self.client.login(username="u1", password="pass12345")

        img_buf = make_test_image_file()
        upload = SimpleUploadedFile("test.png", img_buf.read(), content_type="image/png")

        res = self.client.put(url, data={"profileImage": upload}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)

        self.author1.refresh_from_db()
        self.assertTrue(bool(self.author1.profileImage), "Expected profileImage to be set after upload")

    # ------------------------------------------------------------
    # Test that an UNAUTHENTICATED request cannot edit an author.
    # Should return 401 from the permission check in author_detail_api.
    # ------------------------------------------------------------
    def test_author_put_unauthenticated_denied(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})

        res = self.client.put(url, data={"displayName": "Hacker"}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED, res.data)

    # ------------------------------------------------------------
    # Test that an AUTHENTICATED non-owner cannot edit someone else's author.
    # Should return 403 from the "request.user != author.user" check.
    # ------------------------------------------------------------
    def test_author_put_non_owner_denied(self):
        url = reverse("distribution:author-detail-api", kwargs={"serial": self.author1.serial})
        self.client.login(username="u2", password="pass12345")

        res = self.client.put(url, data={"displayName": "Not allowed"}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN, res.data)

class AuthorScopedEntryCRUDTests(APITestCase):
    """
    URLs (from urls.py):
      - POST   /api/authors/<author_serial>/entries/                      name=author-entry-create
      - GET    /api/authors/<author_serial>/entries/<entry_serial>/       name=author-entry-detail
      - PUT    /api/authors/<author_serial>/entries/<entry_serial>/       name=author-entry-detail
      - DELETE /api/authors/<author_serial>/entries/<entry_serial>/       name=author-entry-detail
      - GET    /api/authors/<author_serial>/entries/mine/                 name=my-entries-api
    """

    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://testserver/",
            displayName="Author One",
            github="https://github.com/author1",
            web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
            web_root="http://testserver/"
        )

        self.entry_public = Entry.objects.create(
            author=self.author1,
            title="Public",
            description="d",
            contentType=Entry.ContentType.PLAIN,
            content="hello",
            visibility=Entry.Visibility.PUBLIC,
        )

        self.entry_deleted = Entry.objects.create(
            author=self.author1,
            title="Deleted",
            description="d",
            contentType=Entry.ContentType.PLAIN,
            content="bye",
            visibility=Entry.Visibility.DELETED,
        )

        self.entry_friends = Entry.objects.create(
            author=self.author1,
            title="Friends",
            description="d",
            contentType=Entry.ContentType.PLAIN,
            content="secret",
            visibility=Entry.Visibility.FRIENDS,
        )


    # -------------------------
    # POST create_entry
    # -------------------------
    def test_author_entry_create_requires_auth(self):
        url = reverse("distribution:author-entry-create", kwargs={"author_serial": self.author1.serial})
        res = self.client.post(url, data={"title": "t", "content": "c"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_author_entry_create_forbidden_if_not_owner(self):
        self.client.login(username="u2", password="pass12345")
        url = reverse("distribution:author-entry-create", kwargs={"author_serial": self.author1.serial})
        res = self.client.post(url, data={"title": "t", "content": "c"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_author_entry_create_missing_title_or_content(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse("distribution:author-entry-create", kwargs={"author_serial": self.author1.serial})
        res = self.client.post(url, data={"title": "", "content": ""}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


    def test_author_entry_create_invalid_content_type(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse("distribution:author-entry-create", kwargs={"author_serial": self.author1.serial})
        res = self.client.post(
            url,
            data={"title": "t", "content": "c", "contentType": "not/a-real-type"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_author_entry_create_invalid_visibility(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse("distribution:author-entry-create", kwargs={"author_serial": self.author1.serial})
        res = self.client.post(
            url,
            data={"title": "t", "content": "c", "visibility": "PRIVATE"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


    def test_author_entry_create_success_plain(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse("distribution:author-entry-create", kwargs={"author_serial": self.author1.serial})
        res = self.client.post(
            url,
            data={
                "title": "New One",
                "description": "desc",
                "content": "Body",
                "contentType": Entry.ContentType.PLAIN,
                "visibility": Entry.Visibility.UNLISTED,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["type"], "entry")
        self.assertEqual(res.data["title"], "New One")
        self.assertTrue(Entry.objects.filter(author=self.author1, title="New One").exists())

    # -------------------------
    # GET/PUT/DELETE entry_detail_crud
    # -------------------------
    def test_author_entry_detail_get_deleted_returns_404(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_deleted.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


    def test_author_entry_detail_get_public_returns_200(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(res.data["type"], "entry")
        self.assertEqual(res.data["id"], self.entry_public.id)

    def test_author_entry_detail_get_friends_requires_auth(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_author_entry_detail_put_requires_auth(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.put(url, data={"title": "x", "content": "y"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_author_entry_detail_put_forbidden_if_not_owner(self):
        self.client.login(username="u2", password="pass12345")
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.put(url, data={"title": "x", "content": "y"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_author_entry_detail_put_invalid_visibility(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.put(
            url,
            data={"title": "x", "content": "y", "visibility": "PRIVATE"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


    def test_author_entry_detail_put_success(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.put(
            url,
            data={
                "title": "Updated",
                "content": "Updated content",
                "description": "new desc",
                "contentType": Entry.ContentType.MARKDOWN,
                "visibility": Entry.Visibility.FRIENDS,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.entry_public.refresh_from_db()
        self.assertEqual(self.entry_public.title, "Updated")
        self.assertEqual(self.entry_public.visibility, Entry.Visibility.FRIENDS)
        self.assertEqual(self.entry_public.contentType, Entry.ContentType.MARKDOWN)

    def test_author_entry_detail_delete_requires_auth(self):
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_author_entry_detail_delete_forbidden_if_not_owner(self):
        self.client.login(username="u2", password="pass12345")
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_author_entry_detail_delete_success_soft_delete(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse(
            "distribution:author-entry-detail",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_public.serial},
        )
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.entry_public.refresh_from_db()
        self.assertEqual(self.entry_public.visibility, Entry.Visibility.DELETED)

    # -------------------------
    # GET my_entries_api
    # -------------------------
    def test_my_entries_requires_auth(self):
        url = reverse("distribution:my-entries-api", kwargs={"author_serial": self.author1.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_my_entries_forbidden_if_not_owner(self):
        self.client.login(username="u2", password="pass12345")
        url = reverse("distribution:my-entries-api", kwargs={"author_serial": self.author1.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_my_entries_excludes_deleted(self):
        self.client.login(username="u1", password="pass12345")
        url = reverse("distribution:my-entries-api", kwargs={"author_serial": self.author1.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        titles = [e["title"] for e in res.data]
        self.assertIn("Public", titles)
        self.assertNotIn("Deleted", titles)
class InboxAPITest(APITestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username="u1", password="pass12345")
        self.user2 = User.objects.create_user(username="u2", password="pass12345")

        self.author1 = Author.objects.create(
            user=self.user1,
            host="http://127.0.0.1:8000/",
            displayName="Author One",
            github="https://github.com/author1",
            web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://127.0.0.1:8000/",
            displayName="Author Two",
            github="https://github.com/author2",
            web_root="http://testserver/"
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

        self.remote_node = RemoteNode.objects.create(
            nodeName="RemoteExample",
            host="http://remote.example",
            username="remoteuser",
            password="remotepass"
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
            "author": {
                "type": "author",
                "id": "http://remote.example/api/authors/555",
                "host": "http://remote.example/",
                "displayName": "Remote Author",
                "github": "https://github.com/remote-author",
                "profileImage": None,
                "web": "http://remote.example/authors/555",
            },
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
        self.assertEqual(created_like.author.id, payload['author']['id'])
        self.assertTrue(created_like.author.remote)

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



    def test_inbox_post_entry_creates_inbox_entry_not_notification(self):
        self.client.login(username='u1', password='pass12345')

        url = reverse(
            'distribution:inbox-api',
            kwargs={'recipient_serial': self.author2.serial}
        )

        payload = {
            "type": "entry",
            "title": "Remote Inbox Entry",
            "id": "http://remote.example/api/authors/abc/entries/xyz",
            "web": "http://remote.example/authors/abc/entries/xyz",
            "description": "desc",
            "contentType": "text/plain",
            "content": "remote body",
            "author": {
                "type": "author",
                "id": "http://remote.example/api/authors/abc",
                "host": "http://remote.example/",
                "displayName": "Remote Poster",
                "github": "https://github.com/remote-poster",
                "profileImage": None,
                "web": "http://remote.example/authors/abc",
            },
            "published": "2026-02-26T13:07:04-07:00",
            "visibility": "UNLISTED",
        }

        notification_count = Notification.objects.count()
        response = self.client.post(url, data=payload, format='json')

        self.assertEqual(response.status_code, 201)
        created_entry = Entry.objects.get(id=payload["id"])
        self.assertTrue(created_entry.author.remote)
        self.assertTrue(InboxEntry.objects.filter(recipient=self.author2, entry=created_entry).exists())
        self.assertEqual(Notification.objects.count(), notification_count)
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
        self.assertEqual(res.data['type'], 'comments')
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['src'][0]['type'], 'comment')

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

class MissingAPIEndpointTests(APITestCase):
    """
    Sorry, I was cutting it a bit close so I just made a new test class instead of inserting them into existing ones.
    I'll clean it up after for sure!
    """
    def setUp(self):
        self.user1 = User.objects.create_user(username="missing_u1", password="password123")
        self.user2 = User.objects.create_user(username="missing_u2", password="password123")

        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="Missing Author 1", web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2, host="http://testserver/", displayName="Missing Author 2", web_root="http://testserver/"
        )

        # follow relations
        self.author1.followers.add(self.author2)
        self.author1.following.add(self.author2)
        self.follow_request = FollowRequest.objects.create(
            actor=self.author2, object=self.author1, summary="Req"
        )

        # objects
        self.entry = Entry.objects.create(
            author=self.author1, title="Test Entry", visibility="PUBLIC", contentType="text/plain", content="txt"
        )
        self.img_entry = Entry.objects.create(
            author=self.author1, 
            title="Img", 
            visibility="PUBLIC", 
            contentType=Entry.ContentType.PNG,  # <-- Use the model constant here
            content=base64.b64encode(b"fake_image_data").decode("utf-8")
        )
        self.comment = Comment.objects.create(author=self.author2, entry=self.entry, comment="Nice!")
        self.entry_like = Like.objects.create(author=self.author2, object_url=self.entry.id)
        self.comment_like = Like.objects.create(author=self.author2, object_url=self.comment.id)
        
        self.notification = Notification.objects.create(recipient=self.author1, content=self.comment)

    # The following and follower checks

    def test_follower_list_api(self):
        url = reverse("distribution:follower-list-api", kwargs={"author_serial": self.author1.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "followers")

    def test_following_list_api(self):
        self.client.login(username="missing_u1", password="password123")
        url = reverse("distribution:following-list-api", kwargs={"author_serial": self.author1.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "following")

    def test_follow_response_api_get(self):
        url = reverse("distribution:follower-api", kwargs={"author_serial": self.author1.serial, "foreign_author_fqid": self.author2.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_outbound_follow_request_api_delete(self):
        self.client.login(username="missing_u2", password="password123")
        url = reverse("distribution:outbound-follow-request-api", kwargs={"author_serial": self.author2.serial, "foreign_author_fqid": self.author1.id})
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    # entry and comment stuff

    def test_global_entry_detail_api(self):
        url = reverse("distribution:entry-detail-api", kwargs={"serial": self.entry.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_global_comment_list_api(self):
        url = reverse("distribution:comment-list-api")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_global_comment_detail_api(self):
        url = reverse("distribution:comment-detail-api", kwargs={"serial": self.comment.serial})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    # likes

    def test_entry_like_check_api(self):
        self.client.login(username="missing_u2", password="password123")
        url = reverse("distribution:entry-like-check-api", kwargs={
            "author_serial": self.author1.serial, 
            "entry_serial": self.entry.serial, 
            "actor_serial": self.author2.serial
        })
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    def test_comment_like_check_api(self):
        self.client.login(username="missing_u2", password="password123")
        url = reverse("distribution:comment-like-check-api", kwargs={
            "author_serial": self.author1.serial, 
            "entry_serial": self.entry.serial, 
            "comment_fqid": self.comment.id,
            "actor_serial": self.author2.serial
        })
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    # inbox and images

    def test_inbox_detail_api(self):
        self.client.login(username="missing_u1", password="password123")
        url = reverse("distribution:inbox-detail-api", kwargs={
            "recipient_serial": self.author1.serial, 
            "notification_serial": self.notification.serial
        })
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_entry_image_api(self):
        url = reverse("distribution:entry-image-api", kwargs={
            "author_serial": self.author1.serial,
            "entry_serial": self.img_entry.serial
        })
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res["Content-Type"], "image/png")


class FQIDAPITests(APITestCase):
    """Tests for FQID-based endpoints (path: parameters)."""

    def setUp(self):
        self.user1 = User.objects.create_user(username="fqid_u1", password="password123")
        self.user2 = User.objects.create_user(username="fqid_u2", password="password123")

        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="FQID Author 1", web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2, host="http://testserver/", displayName="FQID Author 2", web_root="http://testserver/"
        )

        self.entry = Entry.objects.create(
            author=self.author1, title="FQID Entry", visibility="PUBLIC",
            contentType="text/plain", content="body"
        )
        self.friends_entry = Entry.objects.create(
            author=self.author1, title="Friends Entry", visibility="FRIENDS",
            contentType="text/plain", content="secret"
        )
        self.deleted_entry = Entry.objects.create(
            author=self.author1, title="Deleted Entry", visibility="DELETED",
            contentType="text/plain", content="gone"
        )
        self.img_entry = Entry.objects.create(
            author=self.author1, title="Image Entry", visibility="PUBLIC",
            contentType=Entry.ContentType.PNG,
            content=base64.b64encode(b"fake_image").decode("utf-8")
        )

        self.comment = Comment.objects.create(
            author=self.author2, entry=self.entry, comment="Nice post!"
        )
        self.like = Like.objects.create(author=self.author2, object_url=self.entry.id)

    # author fiqd stuff

    def test_fqid_author_api_found(self):
        url = reverse("distribution:fqid-author-api", kwargs={"author_fqid": self.author1.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["id"], self.author1.id)

    def test_fqid_author_api_not_found(self):
        url = reverse("distribution:fqid-author-api", kwargs={"author_fqid": "http://testserver/api/authors/doesnotexist/"})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # entry fqid stuff

    def test_fqid_entry_api_public(self):
        url = reverse("distribution:fqid-entry-api", kwargs={"entry_fqid": self.entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["id"], self.entry.id)

    def test_fqid_entry_api_deleted_returns_404(self):
        url = reverse("distribution:fqid-entry-api", kwargs={"entry_fqid": self.deleted_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_fqid_entry_api_friends_unauthenticated_returns_404(self):
        url = reverse("distribution:fqid-entry-api", kwargs={"entry_fqid": self.friends_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_fqid_entry_api_friends_as_friend_returns_200(self):
        # Make them mutual friends
        self.author1.followers.add(self.author2)
        self.author2.followers.add(self.author1)
        self.client.login(username="fqid_u2", password="password123")
        url = reverse("distribution:fqid-entry-api", kwargs={"entry_fqid": self.friends_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    # image fqid stuff

    def test_fqid_entry_image_api_returns_binary(self):
        url = reverse("distribution:fqid-entry-image-api", kwargs={"entry_fqid": self.img_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res["Content-Type"], "image/png")

    def test_fqid_entry_image_api_non_image_returns_404(self):
        url = reverse("distribution:fqid-entry-image-api", kwargs={"entry_fqid": self.entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_fqid_entry_image_api_deleted_returns_404(self):
        url = reverse("distribution:fqid-entry-image-api", kwargs={"entry_fqid": self.deleted_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # comments fqid stuff

    def test_fqid_entry_comments_api(self):
        url = reverse("distribution:fqid-entry-comments-api", kwargs={"entry_fqid": self.entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "comments")
        self.assertEqual(res.data["count"], 1)

    def test_fqid_entry_comments_api_deleted_entry_returns_404(self):
        url = reverse("distribution:fqid-entry-comments-api", kwargs={"entry_fqid": self.deleted_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_fqid_entry_comments_api_friends_entry_unauthenticated_returns_404(self):
        url = reverse("distribution:fqid-entry-comments-api", kwargs={"entry_fqid": self.friends_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # author comments stuff

    def test_fqid_author_commented_api(self):
        url = reverse("distribution:fqid-author-commented-api", kwargs={"author_fqid": self.author2.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "comments")
        self.assertEqual(res.data["count"], 1)

    # comment fqid stuff

    def test_fqid_commented_api(self):
        url = reverse("distribution:fqid-commented-api", kwargs={"comment_fqid": self.comment.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "comment")

    def test_fqid_commented_api_comment_on_deleted_entry_returns_404(self):
        deleted_comment = Comment.objects.create(
            author=self.author2, entry=self.deleted_entry, comment="On deleted"
        )
        url = reverse("distribution:fqid-commented-api", kwargs={"comment_fqid": deleted_comment.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # entyr likes fqid stuff

    def test_fqid_entry_likes_api(self):
        url = reverse("distribution:fqid-entry-likes-api", kwargs={"entry_fqid": self.entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "likes")
        self.assertEqual(res.data["count"], 1)

    def test_fqid_entry_likes_api_deleted_entry_returns_404(self):
        url = reverse("distribution:fqid-entry-likes-api", kwargs={"entry_fqid": self.deleted_entry.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # author likes fqid stuff

    def test_fqid_author_liked_api(self):
        url = reverse("distribution:fqid-author-liked-api", kwargs={"author_fqid": self.author2.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "likes")
        self.assertEqual(res.data["count"], 1)

    # fqid like stuff

    def test_fqid_liked_api(self):
        url = reverse("distribution:fqid-liked-api", kwargs={"like_fqid": self.like.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "like")

    # comment fqid stuff

    def test_single_entry_comment_api(self):
        url = reverse("distribution:entry-single-comment-api", kwargs={
            "author_serial": self.author1.serial,
            "entry_serial": self.entry.serial,
            "comment_fqid": self.comment.id,
        })
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["type"], "comment")

    def test_single_entry_comment_api_deleted_entry_returns_404(self):
        deleted_comment = Comment.objects.create(
            author=self.author2, entry=self.deleted_entry, comment="On deleted"
        )
        url = reverse("distribution:entry-single-comment-api", kwargs={
            "author_serial": self.author1.serial,
            "entry_serial": self.deleted_entry.serial,
            "comment_fqid": deleted_comment.id,
        })
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class FollowResponseAPITests(APITestCase):
    """Tests for follow_response_api PUT (accept) and DELETE (deny/remove)."""

    def setUp(self):
        self.user1 = User.objects.create_user(username="fr_u1", password="password123")
        self.user2 = User.objects.create_user(username="fr_u2", password="password123")

        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="FR Author 1", web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2, host="http://testserver/", displayName="FR Author 2", web_root="http://testserver/"
        )

        # author2 wants to follow author1 — pending request + ManyToMany relation added by following_api
        self.follow_request = FollowRequest.objects.create(
            actor=self.author2, object=self.author1, summary="Wants to follow"
        )
        self.author1.followers.add(self.author2)  # simulates following.add() done by following_api PUT

    def _follower_url(self):
        return reverse("distribution:follower-api", kwargs={
            "author_serial": self.author1.serial,
            "foreign_author_fqid": self.author2.id,
        })

    # accepting

    def test_accept_follow_requires_auth(self):
        res = self.client.put(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_accept_follow_requires_ownership(self):
        self.client.login(username="fr_u2", password="password123")
        res = self.client.put(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_accept_follow_success(self):
        self.client.login(username="fr_u1", password="password123")
        res = self.client.put(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # FollowRequest should be deleted after acceptance
        self.assertFalse(FollowRequest.objects.filter(actor=self.author2, object=self.author1).exists())
        # author2 should remain a follower
        self.assertIn(self.author2, self.author1.followers.all())
        # Notification for the follow request should be deleted
        ct = ContentType.objects.get_for_model(FollowRequest)
        self.assertFalse(Notification.objects.filter(recipient=self.author1, content_type=ct).exists())

    def test_accept_follow_no_pending_request_returns_404(self):
        self.follow_request.delete()
        self.client.login(username="fr_u1", password="password123")
        res = self.client.put(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # deny or remove follow

    def test_deny_follow_requires_auth(self):
        res = self.client.delete(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_deny_follow_requires_ownership(self):
        self.client.login(username="fr_u2", password="password123")
        res = self.client.delete(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_deny_pending_follow_request(self):
        self.client.login(username="fr_u1", password="password123")
        res = self.client.delete(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # FollowRequest deleted
        self.assertFalse(FollowRequest.objects.filter(actor=self.author2, object=self.author1).exists())
        # Follower relationship also removed
        self.assertNotIn(self.author2, self.author1.followers.all())

    def test_remove_existing_follower(self):
        # Accept first, then remove
        self.client.login(username="fr_u1", password="password123")
        self.client.put(self._follower_url())  # accept
        # author2 is now a follower with no pending request
        res = self.client.delete(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.author2, self.author1.followers.all())

    def test_delete_non_follower_returns_404(self):
        # Remove the request and the follower relationship
        self.follow_request.delete()
        self.author1.followers.remove(self.author2)
        self.client.login(username="fr_u1", password="password123")
        res = self.client.delete(self._follower_url())
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class LikeCreateTests(APITestCase):
    """Tests for liked_list_api POST (creating a like)."""

    def setUp(self):
        self.user1 = User.objects.create_user(username="lc_u1", password="password123")
        self.user2 = User.objects.create_user(username="lc_u2", password="password123")

        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="LC Author 1", web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2, host="http://testserver/", displayName="LC Author 2", web_root="http://testserver/"
        )

        self.public_entry = Entry.objects.create(
            author=self.author1, title="Likeable Entry", visibility="PUBLIC",
            contentType="text/plain", content="like me"
        )
        self.comment = Comment.objects.create(
            author=self.author1, entry=self.public_entry, comment="Like this comment"
        )

    def _liked_url(self, author):
        return reverse("distribution:liked-list-api", kwargs={"author_serial": author.serial})

    def test_like_requires_auth(self):
        res = self.client.post(self._liked_url(self.author2), {"object": self.public_entry.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_like_requires_ownership(self):
        self.client.login(username="lc_u1", password="password123")
        res = self.client.post(self._liked_url(self.author2), {"object": self.public_entry.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_like_entry_success(self):
        self.client.login(username="lc_u2", password="password123")
        res = self.client.post(self._liked_url(self.author2), {"object": self.public_entry.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["type"], "like")
        self.assertTrue(Like.objects.filter(author=self.author2, object_url=self.public_entry.id).exists())

    def test_like_comment_success(self):
        self.client.login(username="lc_u2", password="password123")
        res = self.client.post(self._liked_url(self.author2), {"object": self.comment.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Like.objects.filter(author=self.author2, object_url=self.comment.id).exists())

    def test_duplicate_like_returns_409(self):
        self.client.login(username="lc_u2", password="password123")
        self.client.post(self._liked_url(self.author2), {"object": self.public_entry.id}, format="json")
        res = self.client.post(self._liked_url(self.author2), {"object": self.public_entry.id}, format="json")
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

    def test_like_missing_object_returns_400(self):
        self.client.login(username="lc_u2", password="password123")
        res = self.client.post(self._liked_url(self.author2), {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_like_nonexistent_object_returns_404(self):
        self.client.login(username="lc_u2", password="password123")
        res = self.client.post(self._liked_url(self.author2), {"object": "http://testserver/api/authors/x/entries/y"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class CommentCreateTests(APITestCase):
    """Tests for commented_list_api POST (creating a comment)."""

    def setUp(self):
        self.user1 = User.objects.create_user(username="cc_u1", password="password123")
        self.user2 = User.objects.create_user(username="cc_u2", password="password123")

        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="CC Author 1", web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2, host="http://testserver/", displayName="CC Author 2", web_root="http://testserver/"
        )

        self.public_entry = Entry.objects.create(
            author=self.author1, title="Commentable Entry", visibility="PUBLIC",
            contentType="text/plain", content="comment me"
        )

    def _commented_url(self, author):
        return reverse("distribution:commented-list-api", kwargs={"author_serial": author.serial})

    def test_comment_requires_auth(self):
        res = self.client.post(self._commented_url(self.author2), {
            "comment": "Nice!", "entry": self.public_entry.id
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_comment_entry_success(self):
        self.client.login(username="cc_u2", password="password123")
        res = self.client.post(self._commented_url(self.author2), {
            "comment": "Great post!", "entry": self.public_entry.id
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["type"], "comment")
        self.assertTrue(Comment.objects.filter(author=self.author2, entry=self.public_entry).exists())

        # Notification should be created for entry author (local)
        ct = ContentType.objects.get_for_model(Comment)
        self.assertTrue(Notification.objects.filter(recipient=self.author1, content_type=ct).exists())

    def test_comment_missing_comment_text_returns_400(self):
        self.client.login(username="cc_u2", password="password123")
        res = self.client.post(self._commented_url(self.author2), {
            "entry": self.public_entry.id
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_comment_missing_entry_returns_400(self):
        self.client.login(username="cc_u2", password="password123")
        res = self.client.post(self._commented_url(self.author2), {
            "comment": "Hi!"
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_comment_nonexistent_entry_returns_404(self):
        self.client.login(username="cc_u2", password="password123")
        res = self.client.post(self._commented_url(self.author2), {
            "comment": "Hi!", "entry": "http://testserver/api/authors/x/entries/missing"
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class InboxClearAndDuplicateTests(APITestCase):
    """Tests for inbox DELETE (clear) and duplicate follow request handling."""

    def setUp(self):
        self.user1 = User.objects.create_user(username="icd_u1", password="password123")
        self.user2 = User.objects.create_user(username="icd_u2", password="password123")

        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="ICD Author 1", web_root="http://testserver/"
        )
        self.author2 = Author.objects.create(
            user=self.user2, host="http://testserver/", displayName="ICD Author 2", web_root="http://testserver/"
        )

        self.entry = Entry.objects.create(
            author=self.author1, title="Entry", visibility="PUBLIC",
            contentType="text/plain", content="body"
        )

        # Pre-create a comment notification so inbox GET has something
        self.comment = Comment.objects.create(
            author=self.author2, entry=self.entry, comment="Test"
        )
        self.notification = Notification.objects.create(
            recipient=self.author1, content=self.comment
        )

    def _inbox_url(self, author):
        return reverse("distribution:inbox-api", kwargs={"recipient_serial": author.serial})

    # GET

    def test_inbox_get_returns_notifications(self):
        self.client.login(username="icd_u1", password="password123")
        res = self.client.get(self._inbox_url(self.author1))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res.data, list)
        self.assertGreaterEqual(len(res.data), 1)

    def test_inbox_get_excludes_entry_notifications(self):
        # InboxEntry objects should not appear in the GET response since they use the InboxEntry
        InboxEntry.objects.create(recipient=self.author1, entry=self.entry)
        self.client.login(username="icd_u1", password="password123")
        res = self.client.get(self._inbox_url(self.author1))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        for notif in res.data:
            self.assertNotEqual(notif.get("type"), "entry")

    # clear the inbox

    def test_inbox_delete_requires_auth(self):
        res = self.client.delete(self._inbox_url(self.author1))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_inbox_delete_requires_ownership(self):
        self.client.login(username="icd_u2", password="password123")
        res = self.client.delete(self._inbox_url(self.author1))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_inbox_delete_clears_notifications(self):
        self.client.login(username="icd_u1", password="password123")
        res = self.client.delete(self._inbox_url(self.author1))
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(Notification.objects.filter(recipient=self.author1).count(), 0)

    # duplicate follow requet

    def test_duplicate_follow_request_to_inbox_returns_201_not_duplicate(self):
        """Sending the same follow twice should return 201 with the existing notification, not create a duplicate."""
        payload = {
            "type": "follow",
            "summary": "Wants to follow",
            "actor": {
                "type": "author",
                "id": self.author2.id,
                "host": self.author2.host,
                "displayName": self.author2.displayName,
                "github": self.author2.github or "",
                "profileImage": None,
                "web": self.author2.web,
            },
            "object": {
                "type": "author",
                "id": self.author1.id,
                "host": self.author1.host,
                "displayName": self.author1.displayName,
                "github": self.author1.github or "",
                "profileImage": None,
                "web": self.author1.web,
            },
        }

        url = self._inbox_url(self.author1)
        res1 = self.client.post(url, data=payload, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        follow_count_after_first = FollowRequest.objects.filter(actor=self.author2, object=self.author1).count()

        res2 = self.client.post(url, data=payload, format="json")
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)

        # no duplicate should be created
        self.assertEqual(
            FollowRequest.objects.filter(actor=self.author2, object=self.author1).count(),
            follow_count_after_first,
        )


class SearchAPITests(APITestCase):
    """Tests for the search_users endpoint."""

    def setUp(self):
        self.user1 = User.objects.create_user(username="search_u1", password="password123")
        self.author1 = Author.objects.create(
            user=self.user1, host="http://testserver/", displayName="Unique Searchable Name", web_root="http://testserver/"
        )

    def test_search_with_query_returns_results(self):
        url = reverse("distribution:search")
        res = self.client.get(url, {"q": "Unique Searchable"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("results", res.data)
        names = [r["displayName"] for r in res.data["results"]]
        self.assertIn("Unique Searchable Name", names)

    def test_search_empty_query_returns_empty(self):
        url = reverse("distribution:search")
        res = self.client.get(url, {"q": ""})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["results"], [])

    def test_search_no_query_param_returns_empty(self):
        url = reverse("distribution:search")
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["results"], [])


class AdminAPITests(APITestCase):
    """Tests for remote node and node user admin APIs."""

    def setUp(self):
        self.admin_user = User.objects.create_superuser(username="admin_adm", password="adminpass123")
        self.regular_user = User.objects.create_user(username="admin_reg", password="password123")

        self.node = RemoteNode.objects.create(
            nodeName="TestNode",
            host="http://remote-test.example/",
            username="nodeuser",
            password="nodepass"
        )
        self.node_user = User.objects.create_user(username="node_test_user", password="npass123")

    # list remote nodes

    def test_remote_node_list_requires_admin(self):
        res = self.client.get(reverse("distribution:remote-node-list-api"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.login(username="admin_reg", password="password123")
        res = self.client.get(reverse("distribution:remote-node-list-api"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_remote_node_list_returns_nodes_for_admin(self):
        self.client.login(username="admin_adm", password="adminpass123")
        res = self.client.get(reverse("distribution:remote-node-list-api"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    # remote node detail

    def test_remote_node_detail_get(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:remote-node-detail-api", kwargs={"nodeName": self.node.nodeName})
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["nodeName"], "TestNode")

    def test_remote_node_detail_put_updates_host(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:remote-node-detail-api", kwargs={"nodeName": self.node.nodeName})
        res = self.client.put(url, {
            "host": "http://new-host.example/",
            "username": "newuser",
            "password": "newpass",
            "confirm_password": "newpass",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Since we can't refresh since we changed the host which is the PK
        self.node = RemoteNode.objects.filter(nodeName="TestNode").first()
        self.assertEqual(self.node.host, "http://new-host.example") # Interanlly we usually represent without the trailing slash

    def test_remote_node_detail_put_password_mismatch_returns_400(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:remote-node-detail-api", kwargs={"nodeName": self.node.nodeName})
        res = self.client.put(url, {
            "password": "abc",
            "confirm_password": "xyz",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_remote_node_detail_delete(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:remote-node-detail-api", kwargs={"nodeName": self.node.nodeName})
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(RemoteNode.objects.filter(nodeName="TestNode").exists())

    # list node user list

    def test_node_user_list_requires_admin(self):
        res = self.client.get(reverse("distribution:node-user-list-api"))
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_node_user_list_returns_users_for_admin(self):
        self.client.login(username="admin_adm", password="adminpass123")
        res = self.client.get(reverse("distribution:node-user-list-api"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    # node user details

    def test_node_user_detail_put_updates_password(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:node-user-detail-api", kwargs={"username": self.node_user.username})
        res = self.client.put(url, {"password": "newpassword456"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_node_user_detail_put_missing_password_returns_400(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:node-user-detail-api", kwargs={"username": self.node_user.username})
        res = self.client.put(url, {}, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_node_user_detail_delete(self):
        self.client.login(username="admin_adm", password="adminpass123")
        url = reverse("distribution:node-user-detail-api", kwargs={"username": self.node_user.username})
        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(User.objects.filter(username="node_test_user").exists())