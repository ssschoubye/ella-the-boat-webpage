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


PRIORITY_LAV = "lav"
PRIORITY_MEDIUM = "medium"
PRIORITY_HOEJ = "hoej"

# The long text is what the member chooses between on the form.
PRIORITY_CHOICES = [
    (PRIORITY_LAV, "Lav - Når Søren lige får tid til det"),
    (PRIORITY_MEDIUM, "Medium - Søren burde prioritere det her"),
    (PRIORITY_HOEJ, "Høj - Studiet kan vente, det her skal laves nu!"),
]
# The short one is for the list, and the label is what the issue gets on
# GitHub next to settings.GITHUB_LABEL.
PRIORITY_SHORT = {PRIORITY_LAV: "Lav", PRIORITY_MEDIUM: "Medium", PRIORITY_HOEJ: "Høj"}
PRIORITY_GITHUB_LABELS = {
    PRIORITY_LAV: "prioritet: lav",
    PRIORITY_MEDIUM: "prioritet: medium",
    PRIORITY_HOEJ: "prioritet: høj",
}


class Suggestion(models.Model):
    """Something a member would like the site to do.

    Saved here first and always; the GitHub issue is a copy made afterwards
    (forslag/github.py, ADR 0016), so a suggestion is never lost because
    GitHub was unreachable.
    """

    title = models.CharField("Titel", max_length=200)
    description = models.TextField("Beskrivelse")
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default=STATUS_NY)
    # Chosen by the member, unlike status. Lav is the default so that a higher
    # one is always something a person picked.
    priority = models.CharField("Prioritet", max_length=10, choices=PRIORITY_CHOICES, default=PRIORITY_LAV)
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

    @property
    def priority_short(self):
        return PRIORITY_SHORT.get(self.priority, self.priority)

    @property
    def github_priority_label(self):
        return PRIORITY_GITHUB_LABELS.get(self.priority)
