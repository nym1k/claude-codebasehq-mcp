"""
Thin client for the CodebaseHQ ticket API.

Credentials and project resolution use two files, shared with other
CodebaseHQ tooling that follows the same convention:

  ~/.codebasehq      - CODEBASE_ACCOUNT, CODEBASE_USERNAME, CODEBASE_API_KEY (global)
  .codebase/config   - CODEBASE_PROJECT (per-project)
  .codebase/ids.json - status/priority/category name -> id, if present

Outside a repo (e.g. Claude Desktop), callers pass the project permalink
explicitly; credentials can also come from environment variables, and the
id cache lives in ~/.cache/codebasehq-mcp/<project>.json instead.

Ticket status changes go through the same endpoint as adding a note
(`POST /{project}/tickets/{id}/notes`) with a `changes.status_id` field in
the body. CodebaseHQ has no separate PUT-to-update-status endpoint - an
earlier ad hoc script guessed one and got a silent 404 while the note POST
itself succeeded, which is what update_ticket_status() below is written to
avoid: it verifies the status actually changed by re-reading the ticket
after the write, rather than trusting a 2xx on the note POST.
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API_BASE = "https://api3.codebasehq.com"

_TICKET_ID_RE = re.compile(r"#(\d+)")
# Project permalinks go straight into URL paths and cache file names.
_PROJECT_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_CRED_KEYS = ("CODEBASE_ACCOUNT", "CODEBASE_USERNAME", "CODEBASE_API_KEY")


def _strip_html(text: str | None) -> str | None:
    """Strip tags and decode entities from CodebaseHQ's html_title/html_text
    fields - the activity feed has no plain-text equivalent despite what the
    public docs imply (only these two HTML fields are actually returned).
    """
    if text is None:
        return None
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


class CodebaseConfigError(RuntimeError):
    """Missing or unresolvable credentials/project config."""


class CodebaseAPIError(RuntimeError):
    """A non-2xx response from the CodebaseHQ API."""

    def __init__(self, method: str, url: str, status: int, body: str):
        self.method = method
        self.url = url
        self.status = status
        self.body = body
        super().__init__(f"{method} {url} -> {status}: {body[:300]}")


def _load_env_file(path: Path) -> dict:
    env = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return env


def _read_ids(path: Path) -> dict:
    # A half-written cache is treated as empty: the next call refetches and rewrites it.
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, IsADirectoryError, json.JSONDecodeError):
        return {}


def _find_codebase_dir(start: Path) -> Path | None:
    """Walk upward from `start` looking for a `.codebase/config` file."""
    current = start.resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".codebase" / "config").is_file():
            return candidate / ".codebase"
    return None


@dataclass
class CodebaseProject:
    account: str
    username: str
    api_key: str
    project: str
    ids_path: Path  # status/ticket-type id cache
    statuses: dict  # name -> id, from ids.json if present
    ticket_types: dict  # name -> id, from ids.json if present

    @property
    def auth_header(self) -> str:
        creds = base64.b64encode(
            f"{self.account}/{self.username}:{self.api_key}".encode()
        ).decode()
        return f"Basic {creds}"

    def ticket_url(self, ticket_id: int) -> str:
        return f"https://{self.account}.codebasehq.com/projects/{self.project}/tickets/{ticket_id}"

    def status_id(self, status_name: str) -> int:
        try:
            return self.statuses[status_name]
        except KeyError:
            known = ", ".join(sorted(self.statuses)) or "(none loaded - no ids.json)"
            raise ValueError(
                f"Unknown status {status_name!r}. Known statuses: {known}"
            ) from None

    def ticket_type_id(self, ticket_type_name: str) -> int:
        try:
            return self.ticket_types[ticket_type_name]
        except KeyError:
            known = ", ".join(sorted(self.ticket_types)) or "(none loaded - no ids.json)"
            raise ValueError(
                f"Unknown ticket type {ticket_type_name!r}. Known ticket types: {known}"
            ) from None


def resolve_project(
    project: str | None = None,
    cwd: str | os.PathLike | None = None,
    require_project: bool = True,
) -> CodebaseProject:
    """Credentials come from ~/.codebasehq, overridden by environment variables.
    The project is `project` if given, else CODEBASE_PROJECT from the nearest
    .codebase/config above `cwd`. require_project=False is for account-level
    calls (list_projects, list_users), which need credentials only.
    """
    global_creds_path = Path.home() / ".codebasehq"
    env = _load_env_file(global_creds_path)
    env.update({k: os.environ[k] for k in _CRED_KEYS if os.environ.get(k)})

    codebase_dir = _find_codebase_dir(Path(cwd or os.getcwd()))
    if codebase_dir is not None:
        env.update(_load_env_file(codebase_dir / "config"))
    if project:
        if not _PROJECT_RE.match(project):
            raise CodebaseConfigError(
                f"Invalid project {project!r}: use the project's permalink "
                "(letters, digits, - and _), as list_projects returns it."
            )
        if project != env.get("CODEBASE_PROJECT"):
            codebase_dir = None  # a repo's id cache belongs to its own project
        env["CODEBASE_PROJECT"] = project
    elif codebase_dir is None and not require_project:
        env["CODEBASE_PROJECT"] = ""  # never used: account-level calls are unscoped
    elif codebase_dir is None:
        raise CodebaseConfigError(
            "No project given and no .codebase/config found in the working "
            "directory or any parent. Pass `project` (see list_projects)."
        )

    missing = [k for k in (*_CRED_KEYS, "CODEBASE_PROJECT") if k not in env]
    if missing:
        raise CodebaseConfigError(
            f"Missing credentials: {', '.join(missing)}. Checked {global_creds_path}, "
            "environment variables"
            + (f" and {codebase_dir / 'config'}." if codebase_dir else ".")
        )

    if codebase_dir is not None:
        ids_path = codebase_dir / "ids.json"
    elif not env["CODEBASE_PROJECT"]:
        ids_path = Path(os.devnull)
    else:
        ids_path = Path.home() / ".cache" / "codebasehq-mcp" / f"{env['CODEBASE_PROJECT']}.json"

    cached = _read_ids(ids_path) if ids_path.is_file() else {}
    statuses = cached.get("statuses", {})
    ticket_types = cached.get("ticket_types", {})

    # Accept what people paste from the install form: spaces, a full address,
    # and the profile's "account/username" (auth_header adds the account itself).
    account = re.sub(r"^https?://|\.codebasehq\.com.*$", "", env["CODEBASE_ACCOUNT"].strip())
    return CodebaseProject(
        account=account,
        username=env["CODEBASE_USERNAME"].strip().rsplit("/", 1)[-1],
        api_key=env["CODEBASE_API_KEY"].strip(),
        project=env["CODEBASE_PROJECT"],
        ids_path=ids_path,
        statuses=statuses,
        ticket_types=ticket_types,
    )


class CodebaseClient:
    def __init__(self, cp: CodebaseProject):
        self.cp = cp

    def _request(
        self, method: str, path: str, body: dict | None = None, retries: int = 3, scoped: bool = True
    ):
        url = f"{API_BASE}/{self.cp.project}{path}" if scoped else f"{API_BASE}{path}"
        data = json.dumps(body).encode() if body is not None else None
        headers = {
            "Accept": "application/json",
            "Authorization": self.cp.auth_header,
        }
        if data is not None:
            headers["Content-Type"] = "application/json"

        # A write that timed out may still have landed, and notes can't be deleted.
        if method != "GET":
            retries = 1
        last_err = None
        for attempt in range(retries):
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                # Don't retry on 4xx - it's not going to fix itself.
                raise CodebaseAPIError(method, url, e.code, e.read().decode(errors="replace")) from None
            except Exception as e:  # noqa: BLE001 - network hiccups, worth a retry
                last_err = e
                if attempt < retries - 1:
                    time.sleep(1)
        raise last_err

    # ── Reads ────────────────────────────────────────────────────────────────

    def list_tickets(self, status: str | None = None, assignee: str | None = None) -> list[dict]:
        out = []
        page = 1
        while True:
            data = self._request("GET", f"/tickets?page={page}") or []
            if not data:
                break
            out.extend(item["ticket"] for item in data)
            if len(data) < 20:
                break
            page += 1
        for t in out:
            t["url"] = self.cp.ticket_url(t.get("ticket_id"))
        if status:
            out = [t for t in out if t.get("status", {}).get("name") == status]
        if assignee:
            out = [t for t in out if t.get("assignee") == assignee]
        return out

    def get_ticket(self, ticket_id: int) -> dict:
        data = self._request("GET", f"/tickets/{ticket_id}")
        ticket = data["ticket"] if data and "ticket" in data else data

        # CodebaseHQ doesn't store the description on the ticket resource -
        # it's the oldest entry on the notes endpoint (the comment added when
        # the ticket was filed). Fetch it and surface it as `description` so
        # callers don't have to know this quirk.
        notes = self.get_notes(ticket_id)
        if ticket is not None:
            ticket["url"] = self.cp.ticket_url(ticket.get("ticket_id", ticket_id))
            ticket["notes"] = notes
            ticket["description"] = notes[0]["content"] if notes else None
        return ticket

    def get_notes(self, ticket_id: int) -> list[dict]:
        data = self._request("GET", f"/tickets/{ticket_id}/notes") or []
        notes = [item["ticket_note"] if "ticket_note" in item else item for item in data]
        notes.sort(key=lambda n: n.get("created_at") or "")
        return notes

    def list_statuses(self) -> dict:
        # ids.json starts empty on a fresh project; seed it on first use
        if not self.cp.statuses:
            return self.refresh_statuses()
        return self.cp.statuses

    def _status_id(self, status_name: str) -> int:
        # An unknown name may just mean ids.json is empty or has drifted from
        # the board, so refresh once before rejecting it.
        if status_name not in self.cp.statuses:
            self.refresh_statuses()
        return self.cp.status_id(status_name)

    def refresh_statuses(self) -> dict:
        """Re-fetch the live status list from CodebaseHQ and rewrite ids.json.

        `.codebase/ids.json` is a cached snapshot that drifts as statuses are
        added, renamed, or reordered on the project's Kanban board. This
        re-syncs it from the one place that can't go stale: the API itself.
        Called automatically when the cache is empty or a status name isn't
        in it.
        """
        data = self._request("GET", "/tickets/statuses") or []
        statuses = {
            item["ticketing_status"]["name"]: item["ticketing_status"]["id"]
            for item in data
        }

        ids_path = self.cp.ids_path
        ids_path.parent.mkdir(parents=True, exist_ok=True)
        existing = _read_ids(ids_path)
        existing["project"] = self.cp.project
        existing["statuses"] = statuses
        ids_path.write_text(json.dumps(existing, indent=2) + "\n")

        self.cp.statuses = statuses
        return statuses

    def list_ticket_types(self) -> dict:
        if not self.cp.ticket_types:
            return self.refresh_ticket_types()
        return self.cp.ticket_types

    def _ticket_type_id(self, ticket_type_name: str) -> int:
        if ticket_type_name not in self.cp.ticket_types:
            self.refresh_ticket_types()
        return self.cp.ticket_type_id(ticket_type_name)

    def refresh_ticket_types(self) -> dict:
        """Re-fetch the live ticket-type list from CodebaseHQ and rewrite
        ids.json, mirroring refresh_statuses() above - same staleness problem,
        same fix.
        """
        data = self._request("GET", "/tickets/types") or []
        ticket_types = {
            item["ticketing_type"]["name"]: item["ticketing_type"]["id"]
            for item in data
        }

        ids_path = self.cp.ids_path
        ids_path.parent.mkdir(parents=True, exist_ok=True)
        existing = _read_ids(ids_path)
        existing["project"] = self.cp.project
        existing["ticket_types"] = ticket_types
        ids_path.write_text(json.dumps(existing, indent=2) + "\n")

        self.cp.ticket_types = ticket_types
        return ticket_types

    def list_projects(self) -> list[dict]:
        """All projects on the account the credentials can see (not project-scoped)."""
        data = self._request("GET", "/projects", scoped=False) or []
        return [item["project"] if "project" in item else item for item in data]

    def list_users(self) -> list[dict]:
        """List all users on the account (not project-scoped - CodebaseHQ has no
        per-project users endpoint, so this returns everyone on the account).

        Needed to resolve a username to the assignee_id that assign_ticket()
        actually wants.
        """
        data = self._request("GET", "/users", scoped=False) or []
        return [item["user"] if "user" in item else item for item in data]

    def list_milestones(self) -> list[dict]:
        data = self._request("GET", "/milestones") or []
        return [item.get("ticketing_milestone", item) for item in data]

    def list_activity(self, pages: int = 1, project_scoped: bool = True) -> list[dict]:
        """Fetch recent activity events (ticket notes/status changes, commits,
        deployments, etc.), most recent first, 20 per page.

        This is the only way to see recent note content across a whole
        project in one call, instead of fetching every ticket individually to
        check for new notes - useful for a ticket-hygiene sweep (e.g. spotting
        a PM question left in a note that never got answered). Confirmed
        empirically against the live API that `Accept: application/json` (the
        same header every other method here sends) returns real JSON, despite
        CodebaseHQ's own docs describing this endpoint as RSS/XML-only.

        `title`/`text` are plain text (HTML-stripped from the API's
        html_title/html_text fields, which is all it actually returns).
        `ticket_id` is parsed from the title when present; it's None for
        event types that don't reference a specific ticket (e.g. a commit).
        """
        pages = max(1, min(pages, 10))
        out = []
        for page in range(1, pages + 1):
            data = self._request("GET", f"/activity?page={page}", scoped=project_scoped) or []
            if not data:
                break
            for item in data:
                ev = item.get("event", item)
                title = _strip_html(ev.get("html_title")) or ev.get("title")
                match = _TICKET_ID_RE.search(title or "")
                out.append(
                    {
                        "id": ev.get("id"),
                        "type": ev.get("type"),
                        "timestamp": ev.get("timestamp"),
                        "actor_name": ev.get("actor_name"),
                        "actor_email": ev.get("actor_email"),
                        "title": title,
                        "text": _strip_html(ev.get("html_text")),
                        "ticket_id": int(match.group(1)) if match else None,
                    }
                )
            if len(data) < 20:
                break
        return out

    # ── Writes ───────────────────────────────────────────────────────────────
    # Both go through the notes endpoint - CodebaseHQ has no separate
    # ticket-update route. A status change is a note with a `changes` block.

    def add_note(self, ticket_id: int, content: str) -> dict:
        return self._request(
            "POST", f"/tickets/{ticket_id}/notes", {"ticket_note": {"content": content}}
        )

    def _post_ticket_changes(self, ticket_id: int, note: str, changes: dict) -> dict:
        self._request(
            "POST",
            f"/tickets/{ticket_id}/notes",
            {"ticket_note": {"content": note, "changes": changes}},
        )
        return self.get_ticket(ticket_id)

    def update_ticket_status(self, ticket_id: int, status_name: str, note: str) -> dict:
        status_id = self._status_id(status_name)
        updated = self._post_ticket_changes(ticket_id, note, {"status_id": status_id})
        # Verify rather than trust - a 2xx here previously masked a status
        # change that silently didn't happen.
        actual_status = updated.get("status", {}).get("name")
        if actual_status != status_name:
            raise CodebaseAPIError(
                "POST",
                f"{API_BASE}/{self.cp.project}/tickets/{ticket_id}/notes",
                200,
                f"Note posted but status is {actual_status!r}, not {status_name!r} - "
                "the write did not take effect as expected.",
            )
        return updated

    def assign_ticket(self, ticket_id: int, assignee_id: int, note: str) -> dict:
        updated = self._post_ticket_changes(ticket_id, note, {"assignee_id": assignee_id})
        actual_assignee_id = updated.get("assignee_id")
        if actual_assignee_id != assignee_id:
            raise CodebaseAPIError(
                "POST",
                f"{API_BASE}/{self.cp.project}/tickets/{ticket_id}/notes",
                200,
                f"Note posted but assignee_id is {actual_assignee_id!r}, not {assignee_id!r} - "
                "the write did not take effect as expected.",
            )
        return updated

    def set_ticket_milestone(self, ticket_id: int, milestone_id: int, note: str) -> dict:
        updated = self._post_ticket_changes(ticket_id, note, {"milestone_id": milestone_id})
        actual_milestone_id = updated.get("milestone_id")
        if actual_milestone_id != milestone_id:
            raise CodebaseAPIError(
                "POST",
                f"{API_BASE}/{self.cp.project}/tickets/{ticket_id}/notes",
                200,
                f"Note posted but milestone_id is {actual_milestone_id!r}, not {milestone_id!r} - "
                "the write did not take effect as expected.",
            )
        return updated

    def set_ticket_tags(self, ticket_id: int, tags: str, note: str) -> dict:
        """Set a ticket's tags (a single comma-separated string, e.g. "W35" or
        "W35,urgent" - CodebaseHQ stores tags as one string field, not a list).

        Confirmed via ticket history (2026-08-24, #15's W35 tag) that CodebaseHQ
        records a tags change through this same notes-with-changes mechanism as
        status/assignee/milestone - the resulting note's `updates` field showed
        `{"tags":[null,"W35"]}`, same shape as a status_id change.
        """
        updated = self._post_ticket_changes(ticket_id, note, {"tags": tags})
        actual_tags = updated.get("tags")
        if actual_tags != tags:
            raise CodebaseAPIError(
                "POST",
                f"{API_BASE}/{self.cp.project}/tickets/{ticket_id}/notes",
                200,
                f"Note posted but tags is {actual_tags!r}, not {tags!r} - "
                "the write did not take effect as expected.",
            )
        return updated

    def create_ticket(
        self,
        summary: str,
        description: str | None = None,
        ticket_type: str | None = None,
        status: str | None = None,
    ) -> dict:
        payload: dict[str, str | int] = {"summary": summary}
        if description is not None:
            payload["description"] = description
        if ticket_type is not None:
            # Validates the name against the real per-project type list before
            # sending anything - CodebaseHQ's create endpoint silently falls
            # back to the project's default type for an unrecognized name
            # instead of erroring, so an unvalidated typo (or a type name from
            # a different project) would otherwise create the wrong ticket
            # type with no indication anything was off.
            self._ticket_type_id(ticket_type)
            payload["ticket_type"] = ticket_type
        if status is not None:
            payload["status_id"] = self._status_id(status)
        data = self._request("POST", "/tickets", {"ticket": payload})
        ticket = data["ticket"] if data and "ticket" in data else data

        if ticket_type is not None:
            actual_type = (ticket or {}).get("type", {}).get("name")
            if actual_type != ticket_type:
                raise CodebaseAPIError(
                    "POST",
                    f"{API_BASE}/{self.cp.project}/tickets",
                    200,
                    f"Ticket created but type is {actual_type!r}, not {ticket_type!r} - "
                    "the write did not take effect as expected.",
                )
        if ticket is not None:
            ticket["url"] = self.cp.ticket_url(ticket.get("ticket_id"))
        return ticket
