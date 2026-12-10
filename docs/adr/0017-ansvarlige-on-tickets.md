# 0017. People can be picked as ansvarlige on a ticket

- **Status:** Accepted
- **Date:** 2026-12-08

## Context
[ADR 0011](0011-records-linked-to-accounts.md) took every person dropdown off
the forms: `created_by`, `author`, `booker` and `uploaded_by` are set by the
view from the session, so nobody can book, upload or comment as someone else.
CLAUDE.md says not to add them back, and tests pin that.

Maintenance tickets now need to say who is going to do the work (issue #8).
That cannot come from the session: the person writing the ticket is often not
the person who will fix the thing, and a job can belong to two people.

## Decision
`Ticket.assignees` is a `ManyToManyField` to the user model, and it **is** on
the ticket form, as a list of checkboxes.

This does not reopen ADR 0011. That decision was about fields that record what
someone *did*, where a dropdown lets one person act as another. `assignees`
records what someone is *asked to do*; choosing another person is the whole
point of it. The four authorship fields stay off the forms, and who created
the ticket is still the signed-in account.

- The form offers active accounts, plus anyone already on the ticket, so
  editing a ticket never quietly drops a person whose account was deactivated.
- Names are rendered with the `person` filter, as everywhere else.
- Deleting an account removes it from its tickets and leaves the tickets.

## Consequences
- There is now one place where a person is picked from a list. A new "who"
  field should still default to ADR 0011 unless it is an assignment like this.
- Anyone can assign anyone, and nothing records who made the assignment. That
  fits the rest of the site (no per-user permissions, six people who trust
  each other) and the site sends no email, so being assigned notifies nobody:
  people see it on the board.
- A deactivated account stays listed on tickets it was already assigned to
  until someone unticks it.

## Alternatives considered
- **A single `ForeignKey`.** Simpler to show on a card, but jobs on the boat
  are regularly shared, and the request was for several people.
- **"Tag opgaven" button that assigns the signed-in person only.** Keeps the
  ADR 0011 rule intact with no exception, but then nobody can hand a job to
  someone at a meeting, which is how most of them get handed out.
