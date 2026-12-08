from django.conf import settings
from django.db import models

STATUS_NY = "ny"
STATUS_PLANLAGT = "planlagt"
STATUS_FAERDIG = "faerdig"
STATUS_AFVIST = "afvist"

STATUS_CHOICES = [
    (STATUS_NY, "Ny"),
    (STATUS_PLANLAGT, "Planlagt"),
    (STATUS_FAERDIG, "Færdig"),
    (STATUS_AFVIST, "Afvist"),
]


class Suggestion(models.Model):
    """Something a member would like the site to do.

    Saved here first and always; the GitHub issue is a copy made afterwards
    (forslag/github.py, ADR 0016), so a suggestion is never lost because
    GitHub was unreachable.
    """

    title = models.CharField("Titel", max_length=200)
    description = models.TextField("Beskrivelse")
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default=STATUS_NY)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Foreslået af",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="suggestions",
    )
    created_at = models.DateTimeField("Oprettet", auto_now_add=True)
    updated_at = models.DateTimeField("Opdateret", auto_now=True)

    github_issue_number = models.PositiveIntegerField("GitHub issue", null=True, blank=True)
    github_issue_url = models.URLField("GitHub link", blank=True)
    # The last failure, so /admin/ shows why a suggestion has no issue.
    github_error = models.CharField("GitHub fejl", max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "forslag"
        verbose_name_plural = "forslag"

    def __str__(self):
        return self.title
