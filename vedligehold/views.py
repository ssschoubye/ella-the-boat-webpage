from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CommentForm, TicketForm
from .models import STATUS_CHOICES, STATUS_FAERDIG, SWEEP_AFTER, Ticket, sweep_finished_tickets


def _safe_next(request, fallback):
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return next_url
    return fallback


SORT_MANUAL = "manuel"
# The manual order is the one people arrange with the up/down buttons; the
# others are just ways of looking at the board and store nothing.
MANUAL_ORDER = ("position", "-updated_at")
SORT_CHOICES = [
    (SORT_MANUAL, "Egen rækkefølge"),
    ("deadline", "Deadline"),
    ("opdateret", "Senest opdateret"),
    ("titel", "Titel"),
]
SORT_ORDERINGS = {
    SORT_MANUAL: MANUAL_ORDER,
    "deadline": (F("deadline").asc(nulls_last=True), *MANUAL_ORDER),
    "opdateret": ("-updated_at",),
    # Sorted in Python by danish_sort_key: SQLite's lower() and ordering only
    # know ASCII, which puts Å before a and å before æ.
    "titel": MANUAL_ORDER,
}

# "{|}" are the three characters after "z", so æ, ø and å sort last, in the
# order of the Danish alphabet.
_DANISH_LETTERS = str.maketrans("æøå", "{|}")


def danish_sort_key(text):
    return text.casefold().translate(_DANISH_LETTERS)


def board(request):
    sweep_finished_tickets()
    query = request.GET.get("q", "").strip()
    sort = request.GET.get("sorter", SORT_MANUAL)
    if sort not in SORT_ORDERINGS:
        sort = SORT_MANUAL

    # Everyone who could be on a ticket, plus anyone who is on an open one
    # (a deactivated account keeps its tickets until someone unticks it).
    people = (
        get_user_model()
        .objects.filter(Q(is_active=True) | Q(assigned_tickets__archived=False))
        .distinct()
        .order_by("first_name", "username")
    )
    # An unknown or mistyped id shows the whole board rather than an empty one.
    person = next((user for user in people if str(user.pk) == request.GET.get("ansvarlig")), None)

    tickets = (
        Ticket.objects.filter(archived=False)
        .order_by(*SORT_ORDERINGS[sort])
        .select_related("created_by")
        .prefetch_related("assignees")
    )
    if query:
        tickets = tickets.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if person:
        tickets = tickets.filter(assignees=person)

    # "Ryd søgning" drops the search text and keeps the rest of the view.
    kept = {}
    if sort != SORT_MANUAL:
        kept["sorter"] = sort
    if person:
        kept["ansvarlig"] = person.pk
    clear_search_url = reverse("vedligehold") + (f"?{urlencode(kept)}" if kept else "")

    columns = []
    for i, (value, label) in enumerate(STATUS_CHOICES):
        prev_status = STATUS_CHOICES[i - 1] if i > 0 else None
        next_status = STATUS_CHOICES[i + 1] if i < len(STATUS_CHOICES) - 1 else None
        column_tickets = tickets.filter(status=value)
        if sort == "titel":
            # sorted() is stable, so equal titles keep the manual order.
            column_tickets = sorted(column_tickets, key=lambda ticket: danish_sort_key(ticket.title))
        columns.append({
            "value": value,
            "label": label,
            "tickets": column_tickets,
            "prev_status": prev_status,
            "next_status": next_status,
            # Every other column, neighbours included: the arrows are a
            # shortcut, not the only way to reach the next column over.
            "move_statuses": [c for c in STATUS_CHOICES if c[0] != value],
        })

    context = {
        "columns": columns,
        "query": query,
        "sort": sort,
        "sort_choices": SORT_CHOICES,
        # Up/down swaps a card with its neighbour in the stored order, which
        # only makes sense when that is the order, unfiltered, on screen.
        "can_reorder": sort == SORT_MANUAL and not query and not person,
        "people": people,
        "person": person,
        "clear_search_url": clear_search_url,
    }
    return render(request, "vedligehold/board.html", context)


def ticket_create(request):
    initial = {}
    status = request.GET.get("status", "")
    if status in dict(STATUS_CHOICES):
        initial["status"] = status

    if request.method == "POST":
        form = TicketForm(request.POST)
        if form.is_valid():
            ticket = form.save(commit=False)
            ticket.created_by = request.user
            if ticket.status == STATUS_FAERDIG:
                ticket.completed_at = timezone.now()
            ticket.place_first()
            ticket.save()
            form.save_m2m()
            return redirect("vedligehold_ticket_detail", pk=ticket.pk)
    else:
        form = TicketForm(initial=initial)
    return render(request, "vedligehold/ticket_form.html", {"form": form})


def ticket_edit(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    # The status buttons are hidden on archived tickets, and so is Rediger:
    # a status set here would leave the ticket archived and off the board.
    if ticket.archived:
        return redirect("vedligehold_ticket_detail", pk=ticket.pk)
    if request.method == "POST":
        old_status = ticket.status
        form = TicketForm(request.POST, instance=ticket)
        if form.is_valid():
            ticket = form.save(commit=False)
            # The form has already written the new status onto the instance;
            # put the old one back so set_status() sees the change and keeps
            # completed_at right.
            new_status, ticket.status = ticket.status, old_status
            ticket.set_status(new_status)
            ticket.save()
            form.save_m2m()
            return redirect("vedligehold_ticket_detail", pk=ticket.pk)
    else:
        form = TicketForm(instance=ticket)
    return render(request, "vedligehold/ticket_form.html", {"form": form, "ticket": ticket})


@require_POST
def ticket_delete(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    was_archived = ticket.archived
    ticket.delete()  # its comments go with it (CASCADE)
    return redirect("vedligehold_archive" if was_archived else "vedligehold")


def ticket_detail(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    if request.method == "POST":
        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.ticket = ticket
            comment.author = request.user
            comment.save()
            return redirect("vedligehold_ticket_detail", pk=ticket.pk)
    else:
        form = CommentForm()

    sweep_date = None
    if ticket.status == STATUS_FAERDIG and not ticket.archived and ticket.completed_at:
        sweep_date = ticket.completed_at + SWEEP_AFTER

    context = {
        "ticket": ticket,
        "assignees": ticket.assignees.order_by("first_name", "username"),
        "comments": ticket.comments.all(),
        "form": form,
        "status_choices": [c for c in STATUS_CHOICES if c[0] != ticket.status],
        "sweep_date": sweep_date,
    }
    return render(request, "vedligehold/ticket_detail.html", context)


@require_POST
def move_ticket(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    new_status = request.POST.get("status")
    if new_status in dict(STATUS_CHOICES):
        ticket.set_status(new_status)
        ticket.save()
    return redirect(_safe_next(request, reverse("vedligehold")))


@require_POST
def reorder_ticket(request, pk):
    """Swap a ticket with the one above ("op") or below ("ned") in its column."""
    step = {"op": -1, "ned": 1}.get(request.POST.get("direction"))
    if step is None:
        raise Http404
    with transaction.atomic():
        ticket = get_object_or_404(Ticket, pk=pk, archived=False)
        column = list(Ticket.objects.filter(status=ticket.status, archived=False).order_by(*MANUAL_ORDER))
        # None if someone moved or archived the ticket in the meantime; then
        # there is nothing to swap and the board is simply shown again.
        index = next((i for i, other in enumerate(column) if other.pk == ticket.pk), None)
        target = None if index is None else index + step
        if target is not None and 0 <= target < len(column):
            column[index], column[target] = column[target], column[index]
            for position, other in enumerate(column):
                other.position = position
            # bulk_update leaves updated_at alone: rearranging the board is
            # not an edit of the ticket.
            Ticket.objects.bulk_update(column, ["position"])
    return redirect(_safe_next(request, reverse("vedligehold")))


@require_POST
def archive_ticket(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    ticket.archive()
    ticket.save()
    return redirect(_safe_next(request, reverse("vedligehold_ticket_detail", args=[pk])))


@require_POST
def reopen_ticket(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    # A stale page or a double submit can ask for a ticket that is already
    # open; reopening it again would move it to the top and reset completed_at.
    if ticket.archived:
        ticket.reopen()
        ticket.save()
    return redirect(_safe_next(request, reverse("vedligehold_ticket_detail", args=[pk])))


def archive_list(request):
    sweep_finished_tickets()
    query = request.GET.get("q", "").strip()

    tickets = Ticket.objects.filter(archived=True)
    if query:
        tickets = tickets.filter(Q(title__icontains=query) | Q(description__icontains=query))

    context = {"tickets": tickets, "query": query}
    return render(request, "vedligehold/archive.html", context)
