from django import forms

from .models import PRIORITY_CHOICES, PRIORITY_LAV, Suggestion


class SuggestionForm(forms.ModelForm):
    # No "created_by": the view sets it from the session (ADR 0011). No
    # "status" either -- that is the admin's answer, not the member's.
    description = forms.CharField(
        label="Beskrivelse",
        max_length=5000,
        widget=forms.Textarea(
            attrs={
                "rows": 6,
                "placeholder": (
                    "Beskriv hvad du gerne vil have tilføjet eller fixet. "
                    "Gerne så detaljeret som muligt, så jeg får lavet det rigtigt."
                ),
            }
        ),
    )
    priority = forms.ChoiceField(
        label="Prioritet", choices=PRIORITY_CHOICES, initial=PRIORITY_LAV, widget=forms.RadioSelect
    )

    class Meta:
        model = Suggestion
        fields = ["title", "description", "priority"]
        labels = {"title": "Titel"}
