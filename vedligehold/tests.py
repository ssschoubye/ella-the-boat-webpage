from datetime import date, timedelta
from importlib import import_module

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import STATUS_CHOICES, STATUS_FAERDIG, STATUS_IGANG, STATUS_ONSKE, Comment, Ticket

User = get_user_model()


class AuthorAttributionTests(TestCase):
    """created_by and author are the signed-in account (ADR 0011)."""

    def setUp(self):
        self.anton = User.objects.create_user("anton", first_name="Anton")
        self.someone_else = User.objects.create_user("emil", first_name="Emil")
        self.client.force_login(self.anton)

    def test_a_new_ticket_records_its_real_creator(self):
        self.client.post(
            reverse("vedligehold_ticket_create"),
            {"title": "Skifte zinkanode", "description": "", "status": STATUS_ONSKE},
        )

        self.assertEqual(Ticket.objects.get().created_by, self.anton)

    def test_a_posted_creator_is_ignored(self):
        self.client.post(
            reverse("vedligehold_ticket_create"),
            {
                "title": "Skifte zinkanode",
                "description": "",
                "status": STATUS_ONSKE,
                "created_by": self.someone_else.pk,
            },
        )

        self.assertEqual(Ticket.objects.get().created_by, self.anton)

    def test_a_comment_records_its_real_author(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode", created_by=self.someone_else)

        self.client.post(
            reverse("vedligehold_ticket_detail", args=[ticket.pk]),
            {"text": "Jeg har en anode liggende."},
        )

        comment = Comment.objects.get()
        self.assertEqual(comment.author, self.anton)
        self.assertEqual(comment.ticket, ticket)

    def test_a_posted_comment_author_is_ignored(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode")

        self.client.post(
            reverse("vedligehold_ticket_detail", args=[ticket.pk]),
            {"text": "Hej", "author": self.someone_else.pk},
        )

        self.assertEqual(Comment.objects.get().author, self.anton)

    def test_the_forms_have_no_person_fields(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode")

        create_page = self.client.get(reverse("vedligehold_ticket_create"))
        detail_page = self.client.get(reverse("vedligehold_ticket_detail", args=[ticket.pk]))

        self.assertNotContains(create_page, 'name="created_by"')
        self.assertNotContains(detail_page, 'name="author"')


class EditAndDeleteTests(TestCase):
    def setUp(self):
        self.anton = User.objects.create_user("anton", first_name="Anton")
        self.someone_else = User.objects.create_user("emil", first_name="Emil")
        self.client.force_login(self.anton)
        self.ticket = Ticket.objects.create(title="Skifte zinkanode", created_by=self.someone_else)

    def edit(self, **fields):
        data = {"title": self.ticket.title, "description": "", "status": self.ticket.status, **fields}
        return self.client.post(reverse("vedligehold_ticket_edit", args=[self.ticket.pk]), data)

    def test_editing_changes_the_ticket_but_not_its_creator(self):
        response = self.edit(title="Skifte begge zinkanoder", description="Før søsætning")

        self.assertRedirects(response, reverse("vedligehold_ticket_detail", args=[self.ticket.pk]))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.title, "Skifte begge zinkanoder")
        self.assertEqual(self.ticket.description, "Før søsætning")
        self.assertEqual(self.ticket.created_by, self.someone_else)

    def test_editing_the_status_to_done_and_back_manages_completed_at(self):
        self.edit(status=STATUS_FAERDIG)
        self.ticket.refresh_from_db()
        self.assertIsNotNone(self.ticket.completed_at)

        self.edit(status=STATUS_ONSKE)
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.completed_at)

    def test_deleting_removes_the_ticket_and_its_comments(self):
        Comment.objects.create(ticket=self.ticket, text="Har købt dem", author=self.anton)

        response = self.client.post(reverse("vedligehold_ticket_delete", args=[self.ticket.pk]))

        self.assertRedirects(response, reverse("vedligehold"))
        self.assertFalse(Ticket.objects.exists())
        self.assertFalse(Comment.objects.exists())

    def test_deleting_needs_a_post(self):
        response = self.client.get(reverse("vedligehold_ticket_delete", args=[self.ticket.pk]))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Ticket.objects.exists())

    def test_the_ticket_page_has_both_buttons(self):
        response = self.client.get(reverse("vedligehold_ticket_detail", args=[self.ticket.pk]))

        self.assertContains(response, reverse("vedligehold_ticket_edit", args=[self.ticket.pk]))
        self.assertContains(response, reverse("vedligehold_ticket_delete", args=[self.ticket.pk]))

    def test_an_archived_ticket_cannot_be_edited(self):
        self.ticket.archived = True
        self.ticket.save()
        detail = reverse("vedligehold_ticket_detail", args=[self.ticket.pk])

        self.assertNotContains(self.client.get(detail), reverse("vedligehold_ticket_edit", args=[self.ticket.pk]))
        response = self.edit(title="Ændret", status=STATUS_FAERDIG)

        self.assertRedirects(response, detail)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.title, "Skifte zinkanode")


class BoardMoveTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("anton"))

    def test_every_column_offers_every_other_column_to_move_to(self):
        columns = self.client.get(reverse("vedligehold")).context["columns"]

        for column in columns:
            offered = {value for value, _ in column["move_statuses"]}
            expected = {value for value, _ in STATUS_CHOICES} - {column["value"]}
            self.assertEqual(offered, expected, column["label"])


class AssigneeTests(TestCase):
    """Ansvarlige are picked on the form, unlike created_by (ADR 0017)."""

    def setUp(self):
        self.anton = User.objects.create_user("anton", first_name="Anton")
        self.emil = User.objects.create_user("emil", first_name="Emil")
        self.soren = User.objects.create_user("soren", first_name="Søren")
        self.client.force_login(self.anton)

    def post(self, url, **fields):
        return self.client.post(url, {"title": "Skifte zinkanode", "description": "", "status": STATUS_ONSKE, **fields})

    def test_a_new_ticket_can_have_several_people(self):
        self.post(reverse("vedligehold_ticket_create"), assignees=[self.emil.pk, self.soren.pk])

        ticket = Ticket.objects.get()
        self.assertCountEqual(ticket.assignees.all(), [self.emil, self.soren])
        self.assertEqual(ticket.created_by, self.anton)

    def test_a_new_ticket_needs_nobody(self):
        self.post(reverse("vedligehold_ticket_create"))

        self.assertFalse(Ticket.objects.get().assignees.exists())

    def test_editing_can_change_and_clear_them(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode")
        ticket.assignees.set([self.emil])
        url = reverse("vedligehold_ticket_edit", args=[ticket.pk])

        self.post(url, assignees=[self.soren.pk])
        self.assertCountEqual(ticket.assignees.all(), [self.soren])

        self.post(url)
        self.assertFalse(ticket.assignees.exists())

    def test_the_board_and_the_ticket_page_name_them(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode")
        ticket.assignees.set([self.emil, self.soren])

        board = self.client.get(reverse("vedligehold"))
        detail = self.client.get(reverse("vedligehold_ticket_detail", args=[ticket.pk]))

        for page in (board, detail):
            self.assertContains(page, "Emil")
            self.assertContains(page, "Søren")
        self.assertContains(detail, "Ansvarlige")

    def test_a_deactivated_account_is_not_offered_on_a_new_ticket(self):
        self.emil.is_active = False
        self.emil.save()

        form = self.client.get(reverse("vedligehold_ticket_create")).context["form"]

        self.assertNotIn(self.emil, form.fields["assignees"].queryset)
        self.assertIn(self.soren, form.fields["assignees"].queryset)

    def test_a_deactivated_account_stays_on_a_ticket_it_already_has(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode")
        ticket.assignees.set([self.emil])
        self.emil.is_active = False
        self.emil.save()

        self.post(reverse("vedligehold_ticket_edit", args=[ticket.pk]), title="Ny titel", assignees=[self.emil.pk])

        ticket.refresh_from_db()
        self.assertEqual(ticket.title, "Ny titel")
        self.assertCountEqual(ticket.assignees.all(), [self.emil])

    def test_deleting_an_account_leaves_the_ticket(self):
        ticket = Ticket.objects.create(title="Skifte zinkanode")
        ticket.assignees.set([self.emil])

        self.emil.delete()

        self.assertFalse(Ticket.objects.get().assignees.exists())


class AssigneeFilterTests(TestCase):
    """?ansvarlig=<id> narrows the board to one person's tickets."""

    def setUp(self):
        self.anton = User.objects.create_user("anton", first_name="Anton")
        self.emil = User.objects.create_user("emil", first_name="Emil")
        self.client.force_login(self.anton)
        self.shared = Ticket.objects.create(title="Fælles", status=STATUS_IGANG)
        self.shared.assignees.set([self.anton, self.emil])
        self.emils = Ticket.objects.create(title="Emils")
        self.emils.assignees.set([self.emil])
        self.nobodys = Ticket.objects.create(title="Ingens")

    def titles(self, **params):
        response = self.client.get(reverse("vedligehold"), params)
        return sorted(t.title for column in response.context["columns"] for t in column["tickets"])

    def test_one_person_shows_every_ticket_they_are_on(self):
        self.assertEqual(self.titles(ansvarlig=self.emil.pk), ["Emils", "Fælles"])
        self.assertEqual(self.titles(ansvarlig=self.anton.pk), ["Fælles"])

    def test_no_choice_shows_everything(self):
        self.assertEqual(self.titles(), ["Emils", "Fælles", "Ingens"])
        self.assertEqual(self.titles(ansvarlig=""), ["Emils", "Fælles", "Ingens"])

    def test_an_unknown_person_shows_everything(self):
        self.assertEqual(self.titles(ansvarlig="999999"), ["Emils", "Fælles", "Ingens"])
        self.assertEqual(self.titles(ansvarlig="vrøvl"), ["Emils", "Fælles", "Ingens"])

    def test_it_combines_with_search_and_sort(self):
        self.assertEqual(self.titles(ansvarlig=self.emil.pk, q="Fælles", sorter="titel"), ["Fælles"])

    def test_the_list_offers_people_and_marks_the_chosen_one(self):
        response = self.client.get(reverse("vedligehold"), {"ansvarlig": self.emil.pk})

        self.assertContains(response, f'<option value="{self.emil.pk}" selected>Emil</option>', html=True)
        self.assertContains(response, f'<option value="{self.anton.pk}">Anton</option>', html=True)

    def test_a_deactivated_person_is_listed_only_while_on_an_open_ticket(self):
        self.emil.is_active = False
        self.emil.save()
        self.assertIn(self.emil, self.client.get(reverse("vedligehold")).context["people"])

        Ticket.objects.filter(assignees=self.emil).update(archived=True)
        self.assertNotIn(self.emil, self.client.get(reverse("vedligehold")).context["people"])

    def test_the_arrows_are_hidden_while_filtering(self):
        other = Ticket.objects.create(title="Emils anden")
        other.assignees.set([self.emil])
        url = reverse("vedligehold_ticket_reorder", args=[other.pk])

        self.assertContains(self.client.get(reverse("vedligehold")), url)
        self.assertNotContains(self.client.get(reverse("vedligehold"), {"ansvarlig": self.emil.pk}), url)

    def test_clearing_the_search_keeps_the_person(self):
        response = self.client.get(reverse("vedligehold"), {"ansvarlig": self.emil.pk, "q": "x"})

        self.assertEqual(response.context["clear_search_url"], f"/vedligehold/?ansvarlig={self.emil.pk}")


class DeadlineTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("anton"))
        self.today = timezone.localdate()

    def test_a_deadline_is_saved_from_the_form(self):
        self.client.post(
            reverse("vedligehold_ticket_create"),
            {"title": "Bundmaling", "description": "", "status": STATUS_ONSKE, "deadline": "2027-04-15"},
        )

        self.assertEqual(Ticket.objects.get().deadline, date(2027, 4, 15))

    def test_a_deadline_is_optional_and_can_be_removed(self):
        ticket = Ticket.objects.create(title="Bundmaling", deadline=date(2027, 4, 15))

        self.client.post(
            reverse("vedligehold_ticket_edit", args=[ticket.pk]),
            {"title": "Bundmaling", "description": "", "status": STATUS_ONSKE, "deadline": ""},
        )

        ticket.refresh_from_db()
        self.assertIsNone(ticket.deadline)

    def test_the_edit_form_shows_the_date_in_the_format_the_picker_reads(self):
        ticket = Ticket.objects.create(title="Bundmaling", deadline=date(2027, 4, 15))

        response = self.client.get(reverse("vedligehold_ticket_edit", args=[ticket.pk]))

        self.assertContains(response, 'value="2027-04-15"')

    def test_overdue_starts_the_day_after_the_deadline(self):
        yesterday = Ticket(title="x", deadline=self.today - timedelta(days=1))
        today = Ticket(title="x", deadline=self.today)

        self.assertTrue(yesterday.is_overdue)
        self.assertFalse(today.is_overdue)
        self.assertFalse(Ticket(title="x").is_overdue)

    def test_a_finished_or_archived_ticket_is_never_overdue(self):
        past = self.today - timedelta(days=10)

        self.assertFalse(Ticket(title="x", deadline=past, status=STATUS_FAERDIG).is_overdue)
        self.assertFalse(Ticket(title="x", deadline=past, archived=True).is_overdue)

    def test_the_board_marks_only_the_overdue_card(self):
        Ticket.objects.create(title="I god tid", deadline=self.today + timedelta(days=5))
        on_time = self.client.get(reverse("vedligehold"))
        self.assertContains(on_time, "board__card-deadline")
        self.assertNotContains(on_time, "board__card-deadline--overdue")

        Ticket.objects.create(title="For sent", deadline=self.today - timedelta(days=5))
        self.assertContains(self.client.get(reverse("vedligehold")), "board__card-deadline--overdue", count=1)


class OrderingTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("anton"))

    def make(self, *titles, status=STATUS_ONSKE):
        """Tickets in the given top-to-bottom order."""
        return [Ticket.objects.create(title=title, status=status, position=i) for i, title in enumerate(titles)]

    def column(self, status=STATUS_ONSKE, **params):
        columns = self.client.get(reverse("vedligehold"), params).context["columns"]
        tickets = next(c["tickets"] for c in columns if c["value"] == status)
        return [t.title for t in tickets]

    def move(self, ticket, direction):
        return self.client.post(reverse("vedligehold_ticket_reorder", args=[ticket.pk]), {"direction": direction})

    def test_a_new_ticket_lands_on_top(self):
        self.make("A", "B")

        self.client.post(reverse("vedligehold_ticket_create"), {"title": "Ny", "description": "", "status": STATUS_ONSKE})

        self.assertEqual(self.column(), ["Ny", "A", "B"])

    def test_up_and_down_swap_with_the_neighbour(self):
        a, b, c = self.make("A", "B", "C")

        self.assertRedirects(self.move(c, "op"), reverse("vedligehold"))
        self.assertEqual(self.column(), ["A", "C", "B"])

        self.move(a, "ned")
        self.assertEqual(self.column(), ["C", "A", "B"])

    def test_the_ends_stay_put(self):
        a, b = self.make("A", "B")

        self.move(a, "op")
        self.move(b, "ned")

        self.assertEqual(self.column(), ["A", "B"])

    def test_reordering_is_not_an_edit(self):
        a, b = self.make("A", "B")
        before = Ticket.objects.get(pk=b.pk).updated_at

        self.move(b, "op")

        self.assertEqual(Ticket.objects.get(pk=b.pk).updated_at, before)

    def test_reordering_leaves_other_columns_and_the_archive_alone(self):
        a, b = self.make("A", "B")
        (other,) = self.make("Andet", status=STATUS_IGANG)
        archived = Ticket.objects.create(title="Gammel", archived=True, position=7)
        other.position = 5
        other.save()

        self.move(b, "op")

        self.assertEqual(Ticket.objects.get(pk=other.pk).position, 5)
        self.assertEqual(Ticket.objects.get(pk=archived.pk).position, 7)

    def test_reordering_needs_a_post_and_a_known_direction(self):
        a, b = self.make("A", "B")
        url = reverse("vedligehold_ticket_reorder", args=[b.pk])

        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"direction": "sidelæns"}).status_code, 404)
        self.assertEqual(self.column(), ["A", "B"])

    def test_an_archived_ticket_cannot_be_reordered(self):
        archived = Ticket.objects.create(title="Gammel", archived=True)

        self.assertEqual(self.move(archived, "op").status_code, 404)

    def test_a_moved_ticket_lands_on_top_of_its_new_column(self):
        self.make("A", "B", status=STATUS_IGANG)
        (ticket,) = self.make("Flyttet")

        self.client.post(reverse("vedligehold_ticket_move", args=[ticket.pk]), {"status": STATUS_IGANG})

        self.assertEqual(self.column(STATUS_IGANG), ["Flyttet", "A", "B"])

    def test_editing_without_changing_status_keeps_the_place(self):
        a, b = self.make("A", "B")

        self.client.post(
            reverse("vedligehold_ticket_edit", args=[b.pk]),
            {"title": "B2", "description": "", "status": STATUS_ONSKE},
        )

        self.assertEqual(self.column(), ["A", "B2"])

    def test_a_reopened_ticket_lands_on_top(self):
        self.make("A", "B")
        archived = Ticket.objects.create(title="Genåbnet", archived=True, position=99)

        self.client.post(reverse("vedligehold_ticket_reopen", args=[archived.pk]))

        self.assertEqual(self.column(), ["Genåbnet", "A", "B"])

    def test_sorting_by_deadline_puts_undated_tickets_last(self):
        a, b, c = self.make("Ingen dato", "Sent", "Snart")
        Ticket.objects.filter(pk=b.pk).update(deadline=date(2027, 6, 1))
        Ticket.objects.filter(pk=c.pk).update(deadline=date(2027, 2, 1))

        self.assertEqual(self.column(sorter="deadline"), ["Snart", "Sent", "Ingen dato"])

    def test_sorting_by_title_ignores_case(self):
        self.make("båd", "Anker", "cockpit")

        self.assertEqual(self.column(sorter="titel"), ["Anker", "båd", "cockpit"])

    def test_sorting_by_title_follows_the_danish_alphabet(self):
        """SQLite's own ordering puts Å before a, and å before æ."""
        self.make("ånd", "Ølkasse", "zink", "æble", "Ånd 2", "Anker")

        self.assertEqual(
            self.column(sorter="titel"), ["Anker", "zink", "æble", "Ølkasse", "ånd", "Ånd 2"]
        )

    def test_equal_titles_keep_the_manual_order_when_sorted_by_title(self):
        first, second = self.make("Anker", "anker")

        tickets = self.client.get(reverse("vedligehold"), {"sorter": "titel"}).context["columns"][0]["tickets"]

        self.assertEqual([t.pk for t in tickets], [first.pk, second.pk])

    def test_reopening_an_open_ticket_changes_nothing(self):
        """A stale page or a double submit must not move the ticket to the top."""
        a, b = self.make("A", "B", status=STATUS_FAERDIG)
        done = timezone.now() - timedelta(days=3)
        Ticket.objects.filter(pk=b.pk).update(completed_at=done)

        self.client.post(reverse("vedligehold_ticket_reopen", args=[b.pk]))

        self.assertEqual(self.column(STATUS_FAERDIG), ["A", "B"])
        self.assertEqual(Ticket.objects.get(pk=b.pk).completed_at, done)

    def test_an_unknown_sort_falls_back_to_the_manual_order(self):
        self.make("B", "A")

        response = self.client.get(reverse("vedligehold"), {"sorter": "vrøvl"})

        self.assertEqual(response.context["sort"], "manuel")
        self.assertEqual(self.column(sorter="vrøvl"), ["B", "A"])

    def test_the_arrows_only_show_on_the_unfiltered_manual_order(self):
        a, b = self.make("A", "B")
        url = reverse("vedligehold_ticket_reorder", args=[a.pk])
        board = reverse("vedligehold")

        self.assertContains(self.client.get(board), url)
        self.assertNotContains(self.client.get(board, {"sorter": "titel"}), url)
        self.assertNotContains(self.client.get(board, {"q": "A"}), url)

    def test_searching_keeps_the_chosen_sort(self):
        response = self.client.get(reverse("vedligehold"), {"q": "x", "sorter": "titel"})

        self.assertContains(response, '<option value="titel" selected>')


class AdminOrderingTests(TestCase):
    """/admin/ follows the same rules as the board (place_first, set_status)."""

    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin@example.com", password="x"))
        for position, title in enumerate(["A", "B"], start=-1):
            Ticket.objects.create(title=title, status=STATUS_ONSKE, position=position)

    def form_data(self, **fields):
        data = {
            "title": "Fra admin",
            "description": "",
            "status": STATUS_ONSKE,
            "position": 0,
            "comments-TOTAL_FORMS": 0,
            "comments-INITIAL_FORMS": 0,
        }
        data.update(fields)
        return data

    def titles(self, status):
        return list(
            Ticket.objects.filter(status=status, archived=False)
            .order_by("position", "-updated_at")
            .values_list("title", flat=True)
        )

    def test_a_ticket_added_in_admin_lands_on_top(self):
        response = self.client.post(reverse("admin:vedligehold_ticket_add"), self.form_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.titles(STATUS_ONSKE), ["Fra admin", "A", "B"])

    def test_a_status_change_in_admin_moves_it_on_top_and_sets_completed_at(self):
        Ticket.objects.create(title="Færdig i forvejen", status=STATUS_FAERDIG, position=0)
        ticket = Ticket.objects.get(title="B")

        response = self.client.post(
            reverse("admin:vedligehold_ticket_change", args=[ticket.pk]),
            self.form_data(title="B", status=STATUS_FAERDIG, position=ticket.position),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.titles(STATUS_FAERDIG), ["B", "Færdig i forvejen"])
        self.assertIsNotNone(Ticket.objects.get(pk=ticket.pk).completed_at)

    def test_an_edit_in_admin_without_a_status_change_keeps_the_place(self):
        ticket = Ticket.objects.get(title="B")

        self.client.post(
            reverse("admin:vedligehold_ticket_change", args=[ticket.pk]),
            self.form_data(title="B2", position=ticket.position),
        )

        self.assertEqual(self.titles(STATUS_ONSKE), ["A", "B2"])


class PositionMigrationTests(TestCase):
    def test_existing_tickets_keep_the_order_the_board_showed(self):
        number_positions = import_module("vedligehold.migrations.0003_deadline_assignees_position").number_positions
        now = timezone.now()
        for title, age, status in [("Ældst", 3, STATUS_ONSKE), ("Nyest", 1, STATUS_ONSKE), ("Midt", 2, STATUS_ONSKE),
                                   ("Andet", 5, STATUS_IGANG)]:
            ticket = Ticket.objects.create(title=title, status=status)
            Ticket.objects.filter(pk=ticket.pk).update(updated_at=now - timedelta(days=age))
        stamps = dict(Ticket.objects.values_list("title", "updated_at"))

        number_positions(Ticket)

        ordered = Ticket.objects.filter(status=STATUS_ONSKE).order_by("position")
        self.assertEqual([t.title for t in ordered], ["Nyest", "Midt", "Ældst"])
        self.assertEqual(Ticket.objects.get(title="Andet").position, 0)
        self.assertEqual(dict(Ticket.objects.values_list("title", "updated_at")), stamps)
