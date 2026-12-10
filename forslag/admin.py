import time

from django.contrib import admin, messages
from django.utils.html import format_html

from .github import file_issue, is_configured
from .models import Suggestion


# gunicorn kills a request after 30 seconds and each issue can take five, so
# the action stops starting new ones after this long and says what is left.
ACTION_SECONDS = 15


@admin.register(Suggestion)
class SuggestionAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "priority", "created_by", "created_at", "github_issue")
    list_editable = ("status",)
    list_filter = ("status", "priority", "created_by")
    search_fields = ("title", "description")
    readonly_fields = ("github_issue_number", "github_issue_url", "github_error")
    actions = ["create_github_issues"]

    @admin.display(description="GitHub")
    def github_issue(self, obj):
        if obj.github_issue_number:
            return format_html(
                '<a href="{}" target="_blank" rel="noopener">#{}</a>',
                obj.github_issue_url,
                obj.github_issue_number,
            )
        return obj.github_error or "—"

    @admin.action(description="Opret GitHub issue")
    def create_github_issues(self, request, queryset):
        """The retry path: for suggestions made while GitHub was unreachable
        or before the token was set. Rows that already have an issue are
        skipped, so running it twice files nothing twice."""
        if not is_configured():
            self.message_user(
                request, "DJANGO_GITHUB_TOKEN er ikke sat, så der kan ikke oprettes issues.", messages.ERROR
            )
            return

        missing = list(queryset.filter(github_issue_number__isnull=True))
        started = time.monotonic()
        created = failed = 0
        for suggestion in missing:
            if time.monotonic() - started > ACTION_SECONDS:
                break
            if file_issue(suggestion):
                created += 1
            else:
                failed += 1
        not_tried = len(missing) - created - failed
        if created:
            self.message_user(request, f"Oprettede {created} issue(s).", messages.SUCCESS)
        if failed:
            self.message_user(
                request, f"{failed} kunne ikke oprettes. Se fejlen på forslaget.", messages.ERROR
            )
        if not_tried:
            self.message_user(
                request,
                f"GitHub svarer langsomt, så {not_tried} blev ikke forsøgt. Kør handlingen igen.",
                messages.WARNING,
            )
        if not missing:
            self.message_user(request, "De valgte forslag har allerede et issue.", messages.INFO)
