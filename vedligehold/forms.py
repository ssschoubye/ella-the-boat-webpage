from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from core.templatetags.people import person

from .models import Comment, Ticket

DATE_FORMAT = "%Y-%m-%d"


class AssigneesField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, user):
        return person(user)


class TicketForm(forms.ModelForm):
    deadline = forms.DateField(
        label="Deadline",
        required=False,
        widget=forms.DateInput(attrs={"class": "js-date-picker"}, format=DATE_FORMAT),
        input_formats=[DATE_FORMAT],
    )
    assignees = AssigneesField(
        label="Ansvarlige",
        queryset=get_user_model().objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Ticket
        # No "created_by"/"author": the views set them from the session
        # (ADR 0011). "assignees" is a different thing, a choice of who is
        # asked to do the work (ADR 0017).
        fields = ["title", "description", "status", "deadline", "assignees"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {
            "title": "Titel",
            "description": "Beskrivelse",
            "status": "Status",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Active accounts, plus anyone already on the ticket: saving an edit
        # must not quietly drop a person whose account was since deactivated.
        offered = Q(is_active=True)
        if self.instance.pk:
            offered |= Q(assigned_tickets=self.instance)
        self.fields["assignees"].queryset = (
            get_user_model().objects.filter(offered).distinct().order_by("first_name", "username")
        )


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3, "placeholder": "Skriv en kommentar…"}),
        }
        labels = {
            "text": "Kommentar",
        }
