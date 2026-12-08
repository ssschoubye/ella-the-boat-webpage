"""Files a suggestion as an issue in the site's GitHub repo (ADR 0016).

This is the only code in the project that makes an outbound request. It uses
the standard library on purpose: one POST does not justify a dependency.

Two rules hold everywhere here:
- A failure never reaches the member. The suggestion is already saved; the
  issue is a copy, and /admin/ can make it later.
- Nothing about the person goes into the issue. The repo is public.
"""
import json
import logging
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from django.conf import settings

logger = logging.getLogger(__name__)

API_ROOT = "https://api.github.com"
TIMEOUT_SECONDS = 5


class GitHubError(Exception):
    pass


def is_configured():
    return bool(settings.GITHUB_TOKEN)


def create_issue(title, body):
    """Create one issue and return (number, html_url). Raises GitHubError."""
    payload = {"title": title, "body": body}
    if settings.GITHUB_LABEL:
        payload["labels"] = [settings.GITHUB_LABEL]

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
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = json.loads(response.read())
        return int(data["number"]), str(data["html_url"])
    except HTTPError as error:
        raise GitHubError(f"HTTP {error.code}: {_error_message(error)}") from error
    except OSError as error:  # URLError, timeouts, DNS, refused connections
        raise GitHubError(f"Ingen forbindelse til GitHub: {error}") from error
    except (ValueError, KeyError, TypeError) as error:
        raise GitHubError(f"Uventet svar fra GitHub: {error!r}") from error


def _error_message(error):
    try:
        return str(json.loads(error.read())["message"])
    except Exception:
        return error.reason or "ukendt fejl"


def issue_body(suggestion):
    return (
        f"{suggestion.description.strip()}\n\n"
        "---\n"
        f"_Forslag #{suggestion.pk}, indsendt via {settings.PUBLIC_BASE_URL}_"
    )


def file_issue(suggestion):
    """Give the suggestion a GitHub issue if it can have one and has none.

    Returns True if an issue was created. Never raises: a failure is logged
    and stored on the suggestion for /admin/.
    """
    if not is_configured() or suggestion.github_issue_number:
        return False

    try:
        number, url = create_issue(suggestion.title, issue_body(suggestion))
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
