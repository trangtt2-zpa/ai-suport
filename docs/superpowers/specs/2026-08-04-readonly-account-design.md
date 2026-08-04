# Read-only account for CE Agent web app

## Problem

The CE Agent web app (`apps/ce_workflow_agent`) currently has exactly one shared
login (`WEB_USER`/`WEB_PASSWORD`), which can view every page and perform every
mutating action (post Jira comments, report TestLink results, run browser
automation against CS Tool, sync Quality Time Machine data, etc.). The team
wants to let more people ("mọi người") log in to view and query — Jira/TestLink/
Confluence lookups, CE Knowledge Q&A — without being able to trigger any
mutating action.

## Scope

Confirmed during brainstorming: the existing route split already matches the
desired permission split exactly.

- **Read-only role can do**: every current `GET` route — page views, search/
  lookup routes (Jira, TestLink, Confluence), CE Knowledge Q&A (`/kb`).
- **Read-only role cannot do**: every current `POST` route. All ~20 POST
  routes were checked and confirmed to have a real side effect (local DB/file
  write, or a write to an external system — Jira, TestLink, Teams, GitLab):
  TestLink plan/build/case/report routes, Jira comment, Test Design
  preview/comment, all Quality Time Machine routes (`sync-teams`, `analyze`,
  `context`, `gitlab-context`, `feedback`, `sync-jira`, `sync-testlink`), and
  all Main Feature regression automation routes (the ①②③ Out-App Ticket
  buttons and the 4 `"automated": "single"` module routes).

No route needs special-casing in either direction.

## Credentials

One more shared account, same pattern as the existing single admin account —
no user database, no per-person accounts:

```
WEB_READONLY_USER=qc
WEB_READONLY_PASSWORD=1234
```

Added to `.env` (gitignored) next to the existing `WEB_USER`/`WEB_PASSWORD`.

## Session

`/login` (`app.py:104-110`) checks both credential pairs. On match it sets, in
addition to the existing `session["user"]`:

```python
request.session["role"] = "full"      # WEB_USER match
request.session["role"] = "readonly"  # WEB_READONLY_USER match
```

## Server-side enforcement

UI hiding alone is not enough — a hidden button doesn't stop a direct POST
request, so the actual permission boundary is server-side.

A new dependency in `app.py`:

```python
class ReadOnlyForbidden(Exception):
    pass

def require_write(request: Request, user: str = Depends(require_login)) -> str:
    if request.session.get("role") == "readonly":
        raise ReadOnlyForbidden()
    return user
```

An exception handler for `ReadOnlyForbidden` flashes an error message
("Tài khoản chỉ xem, không có quyền thực hiện thao tác này") and redirects
back to the referring page — same shape as the existing `NotAuthenticated`
handler (`app.py:60-66`), but redirecting back rather than to `/login` since
the user is already authenticated.

Every currently-mutating route swaps its `Depends(require_login)` parameter
for `Depends(require_write)` — a one-line change per route, no other logic
in those routes changes.

## UI hiding

`render()` (`app.py:88-92`) already injects common context (`user`, `flashes`,
`section`) into every template via `ctx.setdefault(...)`. One more line there:

```python
ctx.setdefault("readonly", request.session.get("role") == "readonly")
```

gives every template the flag for free with no per-route changes needed.
Templates with mutating buttons/forms wrap them in `{% if not readonly %}`:
`jira.html`, the TestLink `plans*.html` templates, `feature_detail.html`
(automation "Run"/①②③ buttons), `quality_time_machine.html`, `test_design.html`
("Đăng comment lên Jira").

## Testing

Extend/add a test covering:
- Login with `WEB_READONLY_USER`/`WEB_READONLY_PASSWORD` sets
  `session["role"] == "readonly"`.
- A `require_write`-guarded route returns the forbidden flash + redirect for
  a readonly session.
- The same session can still successfully hit a `GET` route (e.g. `/kb`).

## Out of scope

- Per-user accounts / a user database — explicitly rejected in favor of the
  existing shared-credential pattern.
- Hiding specific `GET` pages from the readonly role — none were requested;
  all read/view/search routes remain open to both roles.
