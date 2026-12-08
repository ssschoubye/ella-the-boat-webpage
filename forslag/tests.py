import io
import json
from unittest import mock
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .github import file_issue
from .models import STATUS_FAERDIG, STATUS_NY, Suggestion

User = get_user_model()

POST = {"title": "Vejrudsigt på forsiden", "description": "Så man kan se vinden før man booker."}


def github_answers(number=7):
    """What urlopen returns when GitHub creates the issue."""
    response = mock.MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(
        {"number": number, "html_url": f"https://github.com/ssschoubye/ella/issues/{number}"}
    ).encode()
    return response


class ForslagTestCase(TestCase):
    """No test here may reach GitHub, whatever a developer's .env holds: the
    token is blanked and urlopen is replaced for every test. Tests of the
    GitHub path switch the token back on themselves."""

    def setUp(self):
        blank = override_settings(GITHUB_TOKEN="", GITHUB_REPO="ssschoubye/ella", GITHUB_LABEL="forslag")
        blank.enable()
        self.addCleanup(blank.disable)

        patcher = mock.patch("forslag.github.urlopen", return_value=github_answers())
        self.urlopen = patcher.start()
        self.addCleanup(patcher.stop)

        self.anton = User.objects.create_user(
            "anton@example.com", email="anton@example.com", first_name="Anton"
        )
        self.someone_else = User.objects.create_user("emil@example.com", first_name="Emil")
        self.client.force_login(self.anton)

    def sent(self):
        """The request handed to urlopen, and its decoded JSON body."""
        request = self.urlopen.call_args.args[0]
        return request, json.loads(request.data)


class AttributionTests(ForslagTestCase):
    """created_by is the signed-in account (ADR 0011)."""

    def test_a_new_suggestion_records_its_real_creator(self):
        response = self.client.post(reverse("forslag_create"), POST)

        self.assertRedirects(response, reverse("forslag"))
        self.assertEqual(Suggestion.objects.get().created_by, self.anton)

    def test_a_posted_creator_is_ignored(self):
        self.client.post(reverse("forslag_create"), {**POST, "created_by": self.someone_else.pk})

        self.assertEqual(Suggestion.objects.get().created_by, self.anton)

    def test_a_posted_status_is_ignored(self):
        """The status is the admin's answer, not something to submit."""
        self.client.post(reverse("forslag_create"), {**POST, "status": STATUS_FAERDIG})

        self.assertEqual(Suggestion.objects.get().status, STATUS_NY)

    def test_the_form_has_no_person_or_status_field(self):
        page = self.client.get(reverse("forslag_create"))

        self.assertNotContains(page, 'name="created_by"')
        self.assertNotContains(page, 'name="status"')


class ListTests(ForslagTestCase):
    def test_everyone_sees_everyones_suggestions(self):
        Suggestion.objects.create(title="Mørkt tema", description="Til aftenbrug.", created_by=self.someone_else)

        page = self.client.get(reverse("forslag"))

        self.assertContains(page, "Mørkt tema")
        self.assertContains(page, "Emil")

    def test_a_suggestion_from_a_deleted_account_still_shows(self):
        Suggestion.objects.create(title="Mørkt tema", description="Til aftenbrug.")

        self.assertContains(self.client.get(reverse("forslag")), "Ukendt")

    def test_only_staff_see_the_github_link(self):
        Suggestion.objects.create(
            title="Mørkt tema",
            description="Til aftenbrug.",
            github_issue_number=7,
            github_issue_url="https://github.com/ssschoubye/ella/issues/7",
        )

        self.assertNotContains(self.client.get(reverse("forslag")), "issues/7")

        self.anton.is_staff = True
        self.anton.save()
        self.assertContains(self.client.get(reverse("forslag")), "issues/7")


class WithoutATokenTests(ForslagTestCase):
    def test_the_suggestion_is_saved_and_nothing_is_sent(self):
        self.client.post(reverse("forslag_create"), POST)

        suggestion = Suggestion.objects.get()
        self.assertIsNone(suggestion.github_issue_number)
        self.assertEqual(suggestion.github_error, "")
        self.urlopen.assert_not_called()


class GitHubIssueTests(ForslagTestCase):
    """ADR 0016."""

    def setUp(self):
        super().setUp()
        # Here rather than as a class decorator, which would be applied before
        # the base setUp blanks the token and so be undone by it.
        token = override_settings(GITHUB_TOKEN="github_pat_test")
        token.enable()
        self.addCleanup(token.disable)

    def test_submitting_files_one_issue_in_the_repo(self):
        self.client.post(reverse("forslag_create"), POST)

        self.urlopen.assert_called_once()
        request, payload = self.sent()
        self.assertEqual(request.full_url, "https://api.github.com/repos/ssschoubye/ella/issues")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer github_pat_test")
        self.assertEqual(payload["title"], POST["title"])
        self.assertIn(POST["description"], payload["body"])
        self.assertEqual(payload["labels"], ["forslag"])

    def test_the_request_has_a_timeout(self):
        """Without one a hung connection would hold a gunicorn worker."""
        self.client.post(reverse("forslag_create"), POST)

        self.assertEqual(self.urlopen.call_args.kwargs["timeout"], 5)

    def test_the_issue_is_recorded_on_the_suggestion(self):
        self.client.post(reverse("forslag_create"), POST)

        suggestion = Suggestion.objects.get()
        self.assertEqual(suggestion.github_issue_number, 7)
        self.assertEqual(suggestion.github_issue_url, "https://github.com/ssschoubye/ella/issues/7")

    def test_the_issue_says_nothing_about_who_suggested_it(self):
        """The repo is public; the site is not."""
        self.client.post(reverse("forslag_create"), POST)

        sent = self.urlopen.call_args.args[0].data.decode()
        for private in ("Anton", "anton", "example.com"):
            with self.subTest(private=private):
                self.assertNotIn(private, sent)

    @override_settings(GITHUB_LABEL="")
    def test_an_empty_label_setting_sends_no_labels(self):
        self.client.post(reverse("forslag_create"), POST)

        self.assertNotIn("labels", self.sent()[1])

    def test_a_rejected_token_does_not_lose_the_suggestion(self):
        self.urlopen.side_effect = HTTPError(
            "https://api.github.com", 401, "Unauthorized", {}, io.BytesIO(b'{"message": "Bad credentials"}')
        )

        response = self.client.post(reverse("forslag_create"), POST)

        self.assertRedirects(response, reverse("forslag"))
        suggestion = Suggestion.objects.get()
        self.assertIsNone(suggestion.github_issue_number)
        self.assertEqual(suggestion.github_error, "HTTP 401: Bad credentials")

    def test_an_unreachable_github_does_not_lose_the_suggestion(self):
        for failure in (URLError("no route"), TimeoutError("timed out")):
            with self.subTest(failure=failure):
                Suggestion.objects.all().delete()
                self.urlopen.side_effect = failure

                response = self.client.post(reverse("forslag_create"), POST)

                self.assertRedirects(response, reverse("forslag"))
                self.assertTrue(Suggestion.objects.get().github_error)

    def test_a_nonsense_answer_does_not_lose_the_suggestion(self):
        self.urlopen.return_value.__enter__.return_value.read.return_value = b"<html>"

        response = self.client.post(reverse("forslag_create"), POST)

        self.assertRedirects(response, reverse("forslag"))
        self.assertTrue(Suggestion.objects.get().github_error)

    def test_the_error_never_contains_the_token(self):
        self.urlopen.side_effect = URLError("no route")

        self.client.post(reverse("forslag_create"), POST)

        self.assertNotIn("github_pat_test", Suggestion.objects.get().github_error)

    def test_a_suggestion_is_never_filed_twice(self):
        suggestion = Suggestion.objects.create(**POST, github_issue_number=3)

        self.assertFalse(file_issue(suggestion))
        self.urlopen.assert_not_called()

    def test_a_later_success_clears_the_earlier_error(self):
        suggestion = Suggestion.objects.create(**POST, github_error="HTTP 401: Bad credentials")

        self.assertTrue(file_issue(suggestion))

        suggestion.refresh_from_db()
        self.assertEqual(suggestion.github_error, "")
        self.assertEqual(suggestion.github_issue_number, 7)


class AdminActionTests(ForslagTestCase):
    """The retry path for suggestions that have no issue yet."""

    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser("admin@example.com", password="x"))
        self.unfiled = Suggestion.objects.create(**POST)
        self.filed = Suggestion.objects.create(title="Mørkt tema", description="Aften.", github_issue_number=3)

    def run_action(self):
        return self.client.post(
            reverse("admin:forslag_suggestion_changelist"),
            {"action": "create_github_issues", "_selected_action": [self.unfiled.pk, self.filed.pk]},
            follow=True,
        )

    @override_settings(GITHUB_TOKEN="github_pat_test")
    def test_it_files_the_ones_without_an_issue_and_skips_the_rest(self):
        self.run_action()

        self.urlopen.assert_called_once()
        self.unfiled.refresh_from_db()
        self.filed.refresh_from_db()
        self.assertEqual(self.unfiled.github_issue_number, 7)
        self.assertEqual(self.filed.github_issue_number, 3)

    def test_without_a_token_it_says_so_and_sends_nothing(self):
        response = self.run_action()

        self.assertContains(response, "DJANGO_GITHUB_TOKEN")
        self.urlopen.assert_not_called()
