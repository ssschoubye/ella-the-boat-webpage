from datetime import timedelta

from django.shortcuts import redirect, render
from django.utils import timezone

from .forms import SuggestionForm
from .github import file_issue
from .models import Suggestion


DOUBLE_SUBMIT_WINDOW = timedelta(minutes=1)


def suggestion_list(request):
    suggestions = Suggestion.objects.select_related("created_by")
    return render(request, "forslag/suggestion_list.html", {"suggestions": suggestions})


def suggestion_create(request):
    if request.method == "POST":
        form = SuggestionForm(request.POST)
        if form.is_valid():
            # A second click while the first request waits on GitHub: the
            # first one has already saved the row, so this one has nothing to
            # add and would only make a second public issue.
            already_sent = Suggestion.objects.filter(
                created_by=request.user,
                title=form.cleaned_data["title"],
                description=form.cleaned_data["description"],
                created_at__gt=timezone.now() - DOUBLE_SUBMIT_WINDOW,
            ).exists()
            if already_sent:
                return redirect("forslag")
            suggestion = form.save(commit=False)
            suggestion.created_by = request.user
            suggestion.save()
            # After the save, and it never raises: the suggestion must not
            # depend on GitHub answering (ADR 0016).
            file_issue(suggestion)
            return redirect("forslag")
    else:
        form = SuggestionForm()

    return render(request, "forslag/suggestion_form.html", {"form": form})
