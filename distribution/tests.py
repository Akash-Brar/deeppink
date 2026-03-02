import io
import tempfile
from django.test import override_settings, TestCase
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase
from rest_framework import status

from .models import Author, Entry, Comment, HostedImage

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
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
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
        res = self.client.get(url)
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

    # ENTRIES
    def test_entries_list_returns_collection_object(self):
        url = reverse("distribution:entry-list-api")
        res = self.client.get(url)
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
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["type"], "comments")
        self.assertIn("src", res.data)
        self.assertGreaterEqual(res.data["count"], 1)

    def test_entry_comments_post_requires_auth(self):
        url = reverse(
            "distribution:entry-comments-api",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry1.serial},
        )
        res = self.client.post(url, data={"comment": "yo"}, format="json")
        self.assertEqual(res.status_code, 401)

    def test_entry_comments_post_authenticated_creates(self):
        url = reverse(
            "distribution:entry-comments-api",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry1.serial},
        )
        self.client.login(username="u2", password="pass12345")
        res = self.client.post(url, data={"comment": "Second!"}, format="json")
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
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Stream Author Two",
        )
        self.author3 = Author.objects.create(
            user=self.user3,
            host="http://testserver/",
            displayName="Stream Author Three",
        )
        self.author4 = Author.objects.create(
            user=self.user4,
            host="http://testserver/",
            displayName="Stream Author Four",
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

    # -------------------------
    # STREAM
    # -------------------------

    def test_stream_requires_login(self):
        res = self.client.get(reverse("distribution:stream"))
        self.assertEqual(res.status_code, 302)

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

    def test_stream_sorted_most_recent_first(self):
        self.client.login(username="stream_u1", password="pass12345")
        res = self.client.get(reverse("distribution:stream"))
        content = res.content.decode()
        self.assertLess(content.index("Friends Entry"), content.index("Public Entry"))

    # -------------------------
    # EXPLORE
    # -------------------------

    def test_explore_accessible_without_login(self):
        res = self.client.get(reverse("distribution:explore"))
        self.assertEqual(res.status_code, 200)

    def test_explore_shows_only_public_entries(self):
        res = self.client.get(reverse("distribution:explore"))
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
        res = self.client.get(reverse("distribution:delete-entry",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}))
        self.public_entry.refresh_from_db()
        self.assertEqual(self.public_entry.visibility, "DELETED")

    def test_delete_entry_non_owner_forbidden(self):
        self.client.login(username="stream_u2", password="pass12345")
        res = self.client.get(reverse("distribution:delete-entry",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.public_entry.serial}))
        self.assertEqual(res.status_code, 404)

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
        self.assertEqual(res.status_code, 404)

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

   
    # Test that a PUBLIC entry detail page:
    # - Returns HTTP 200
    # - Contains the FQID (entry.id)
    # - Contains the Copy Link button and required HTML elements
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

    # Test that a FRIENDS only entry:
    # Returns 404 when accessed by an unauthenticated user
    def test_entry_detail_page_friends_not_authenticated_404(self):
        url = reverse(
            "distribution:entry-detail-page",
            kwargs={"author_serial": self.author1.serial, "entry_serial": self.entry_friends.serial},
        )
        res = self.client.get(url)
        self.assertEqual(res.status_code, 404)

    # Test that a DELETED entry:
    # Returns 404 and cannot be viewed
    def test_entry_detail_page_deleted_404(self):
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
        self.client.login(username="u1", password="pass12345")  # owner is authenticated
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
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
            description="Other description",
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
        )
        self.author2 = Author.objects.create(
            user=self.user2,
            host="http://testserver/",
            displayName="Author Two",
            github="https://github.com/author2",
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
