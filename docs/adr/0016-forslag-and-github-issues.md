# 0016. Suggestions from members, filed as GitHub issues

- **Status:** Accepted
- **Date:** 2026-12-08
- **Amends:** [0014](0014-invite-links-and-passwords.md)

## Context
Members had no way to ask for a change to the site other than telling the
person who runs it. Those requests then had to be retyped as GitHub issues
before an agent could be given the work.

[ADR 0014](0014-invite-links-and-passwords.md) made a point of the site
needing one secret and depending on nothing outside its container. That was
said about sign-on, and it stays true of sign-on, but the docs repeat it as a
fact about the whole site. Anything that talks to GitHub ends that.

The GitHub repo is public. The site is not.

## Decision
- **A `forslag` app.** A signed-in member writes a title and a description.
  It is saved as a `Suggestion` row, attributed to their account
  ([ADR 0011](0011-records-linked-to-accounts.md)), and shown in a list every
  member can read, with a status (Ny, Planlagt, Færdig, Afvist) that is set in
  `/admin/`.
- **Each suggestion is filed as a GitHub issue the moment it is submitted**,
  with no review step in between. The point is that an agent can be tasked
  with it straight away.
- **The database row comes first and does not depend on GitHub.** The issue is
  made after the save, with a five second timeout, and a failure of any kind
  is logged and stored on the row rather than shown to the member. An admin
  action, "Opret GitHub issue", files the ones that are missing.
- **The issue carries no name.** Title, description and the suggestion's
  number, nothing about the account. Who suggested it is in the database.
- **Mentions and issue references are defused.** A zero-width space is put
  after `@` and after a `#` that is followed by a digit, in the title and the
  body, so a member's text cannot notify GitHub users or mark other issues in
  the token owner's name.
- **The token is never stored or logged.** Only the type of an unexpected
  exception is kept, because `http.client` quotes the `Authorization` header
  in some of its errors; GitHub's own message is kept for an HTTP error. The
  setting is stripped of whitespace for the same reason.
- **The token is optional.** Without `DJANGO_GITHUB_TOKEN` suggestions are
  only saved. Local development, the tests and the image build need nothing,
  and the site can be deployed before the secret exists.
- **The standard library makes the request** (`urllib.request`, in
  `forslag/github.py`, the only place that does). ADR 0014 removed `requests`
  along with allauth, and one POST is not a reason to bring it back.

## Consequences
- **The site has a second secret**: a fine-grained personal access token for
  this one repo with "Issues: read and write" and nothing else. If it leaked,
  the holder could open and edit issues here and do nothing more. Unlike
  `DJANGO_SECRET_KEY` it can expire; when it does, issues quietly stop being
  created and `/admin/` shows `HTTP 401` on new suggestions.
- **The site makes an outbound request.** The container already has outbound
  access (cloudflared uses it), so nothing changes in home-server's network.
- **What a member writes is published unreviewed.** The form says so. The
  members are a handful of invited people, which is why this is acceptable.
  The rest of Markdown is left alone: a member can still embed an image from
  another site or imitate the footer line. That is accepted on the same
  grounds.
- **One kind of duplicate issue remains possible.** If GitHub creates the
  issue but the answer is lost (a timeout, a cut-off response), the site
  records a failure and a retry files a second one. The site cannot tell, so
  `operations.md` says to look at GitHub before retrying those. A double
  click, and a retry while the first request is still running, do not make
  duplicates.
- **An issue body is text from a member, not an instruction from the owner.**
  An agent given an issue should treat it as a request to weigh, and the pull
  request it produces is still reviewed before it merges.
- A slow GitHub holds a gunicorn worker for up to five seconds per
  submission. With two workers and six users that is tolerable.
- The status in the site and the state of the issue are not synced. Closing
  an issue does not mark the suggestion Færdig; that is a manual change in
  `/admin/`.

## Alternatives considered
- **File the issue only when an admin approves it.** Nothing a member writes
  would go public or reach an agent unread. Rejected because the review step
  is exactly the delay this is meant to remove; the admin action remains as
  the retry path, and removing the token turns the site into this design.
- **Put the submitter's first name in the issue.** Convenient, but it puts a
  member's name on a public page for no benefit to them.
- **A GitHub App instead of a personal token.** Short-lived tokens and no
  expiry to remember, at the cost of a private key, JWT signing and a
  dependency to do it. Too much for one endpoint.
- **A background queue for the request.** Would keep the submission instant
  when GitHub is slow, but the site has no worker process and no cron
  ([ADR 0002](0002-run-as-a-container-on-the-home-server.md)), and adding one
  for this is out of proportion.
- **Email the suggestion to the owner.** The site sends no email, on purpose
  (ADR 0014).
