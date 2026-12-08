from django import forms

from .models import Suggestion


class SuggestionForm(forms.ModelForm):
    # No "created_by": the view sets it from the session (ADR 0011). No
    # "status" either -- that is the admin's answer, not the member's.
    description = forms.CharField(
        label="Beskrivelse",
        max_length=5000,
        widget=forms.Textarea(
            attrs={"rows": 6, "placeholder": "Hvad skal siden kunne, og hvorfor ville det være rart?"}
        ),
    )

    class Meta:
        model = Suggestion
        fields = ["title", "description"]
        labels = {"title": "Titel"}
