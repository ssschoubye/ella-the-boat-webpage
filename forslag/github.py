"""Files a suggestion as an issue in the site's GitHub repo (ADR 0016).

This is the only code in the project that makes an outbound request. It uses
the standard library on purpose: one POST does not justify a dependency.

Three rules hold everywhere here:
- A failure never reaches the member. The suggestion is already saved; the
  issue is a copy, and /admin/ can make it later.
- Nothing about the person goes into the issue. The repo is public.
- The token never goes into a log line or the database. The text of an
  exception that is not GitHub's own answer is therefore not stored, only its
  type: http.client quotes the Authorization header in some of its errors.
"""
import json
import logging
import re
from datetime import timedelta
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)

API_ROOT = "https://api.github.com"
TIMEOUT_SECONDS = 5

# Stored in github_error while a request is in flight, so that a second
# attempt on the same row (a retry from /admin/ during a slow submit) waits
# instead of filing a duplicate. A claim older than CLAIM_SECONDS belongs to a
# request that died and may be taken over.
FILING = "Opretter issue…"
CLAIM_SECONDS = 60


class GitHubError(Exception):
    pass


def is_configured():
    return bool(settings.GITHUB_TOKEN)


def create_issue(title, body, extra_labels=()):
    """Create one issue and return (number, html_url). Raises GitHubError.

    extra_labels go next to settings.GITHUB_LABEL. With that setting empty the
    issue gets no labels at all.
    """
    payload = {"title": title, "body": body}
    if settings.GITHUB_LABEL:
        payload["labels"] = [settings.GITHUB_LABEL, *extra_labels]

    try:
        request = Request(
            f"{API_ROOT}/repos/{settings.GITHUB_REPO}/issues",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.GITHUB_TOKEN}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
                # GitHub rejects requests without one.
                "User-Agent": "ella-forslag",
            },
        )
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = json.loads(response.read())
        return int(data["number"]), str(data["html_url"])
    except HTTPError as error:
        raise GitHubError(f"HTTP {error.code}: {_error_message(error)}") from error
    except OSError as error:  # URLError, timeouts, DNS, refused connections
        raise GitHubError(f"Ingen forbindelse til GitHub ({type(error).__name__})") from error
    except HTTPException as error:  # a cut-off or garbled answer, an illegal URL
        raise GitHubError(f"Ugyldigt svar fra GitHub ({type(error).__name__})") from error
    except (ValueError, KeyError, TypeError) as error:
        # Includes the ValueError for an illegal header value, whose text
        # quotes the token. Only the type is kept.
        raise GitHubError(f"Uventet svar fra GitHub ({type(error).__name__})") from error


def _error_message(error):
    try:
        return str(json.loads(error.read())["message"])
    except Exception:
        return error.reason or "ukendt fejl"


def public_text(text):
    """Member text as it may be sent to the public repo.

    A zero-width space after "@" and before the digits of "#12" stops GitHub
    from turning them into mentions and issue references: those would notify
    strangers, and mark other issues, in the token owner's name.
    """
    text = re.sub(r"@(?=\w)", "@\u200b", text)
    return re.sub(r"#(?=\d)", "#\u200b", text)


def issue_body(suggestion):
    # "nr." and not "#": "#7" here would link to issue 7.
    return (
        f"{public_text(suggestion.description.strip())}\n\n"
        "---\n"
        f"_Forslag nr. {suggestion.pk}, indsendt via {settings.PUBLIC_BASE_URL}_"
    )


def _claim(suggestion):
    """Mark the row as being filed. False if it has an issue or a request for
    it is already under way; one UPDATE, so two callers cannot both win."""
    now = timezone.now()
    in_flight = Q(github_error=FILING, updated_at__gt=now - timedelta(seconds=CLAIM_SECONDS))
    claimed = (
        type(suggestion)
        .objects.filter(pk=suggestion.pk, github_issue_number__isnull=True)
        .exclude(in_flight)
        .update(github_error=FILING, updated_at=now)
    )
    return claimed == 1


def file_issue(suggestion):
    """Give the suggestion a GitHub issue if it can have one and has none.

    Returns True if an issue was created. Never raises: a failure is logged
    and stored on the suggestion for /admin/.
    """
    if not is_configured() or suggestion.github_issue_number:
        return False
    if not _claim(suggestion):
        return False

    try:
        try:
            priority_label = suggestion.github_priority_label
            number, url = create_issue(
                public_text(suggestion.title),
                issue_body(suggestion),
                extra_labels=[priority_label] if priority_label else [],
            )
        except GitHubError:
            raise
        except Exception as error:
            # "Never raises" must not depend on the list of exceptions in
            # create_issue being complete.
            raise GitHubError(f"Uventet fejl ({type(error).__name__})") from error
    except GitHubError as error:
        logger.warning("Could not file suggestion %s on GitHub: %s", suggestion.pk, error)
        suggestion.github_error = str(error)[:500]
        suggestion.save(update_fields=["github_error", "updated_at"])
        return False

    suggestion.github_issue_number = number
    suggestion.github_issue_url = url
    suggestion.github_error = ""
    suggestion.save(
        update_fields=["github_issue_number", "github_issue_url", "github_error", "updated_at"]
    )
    return True
