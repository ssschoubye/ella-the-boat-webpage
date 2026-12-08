from django.shortcuts import redirect, render

from .forms import SuggestionForm
from .github import file_issue
from .models import Suggestion


def suggestion_list(request):
    suggestions = Suggestion.objects.select_related("created_by")
    return render(request, "forslag/suggestion_list.html", {"suggestions": suggestions})


def suggestion_create(request):
    if request.method == "POST":
        form = SuggestionForm(request.POST)
        if form.is_valid():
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
