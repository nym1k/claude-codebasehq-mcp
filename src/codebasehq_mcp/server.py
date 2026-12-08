"""
MCP server exposing CodebaseHQ ticket operations over stdio.

Every tool takes an optional `project` (the CodebaseHQ project permalink).
Without it, the project is resolved from the server process's cwd, same
convention Serena uses (`--project-from-cwd`): Claude Code launches stdio MCP
servers with cwd set to wherever the session's repo is, so this walks upward
from there looking for `.codebase/config`. Claude Desktop has no repo, so
there the project is passed per call (list_projects shows the permalinks).
"""

from __future__ import annotations

import importlib

from mcp.server.fastmcp import FastMCP

from . import client as _client_module

mcp = FastMCP(
    "codebasehq",
    instructions=(
        "Every tool takes an optional `project`: the CodebaseHQ project permalink. "
        "Pass it whenever the conversation is about a specific project; call "
        "list_projects to match a project name to its permalink. Omit it only "
        "when working inside a repo that has a .codebase/config."
    ),
)


def _client(project: str | None = None, require_project: bool = True):
    # Reload client.py from disk on every call, so edits made mid-session
    # (fixing a bug, adding a field) take effect on the next tool call
    # instead of requiring a full session restart - this process is a
    # long-lived stdio subprocess that would otherwise keep running the
    # version of the module it started with.
    #
    # Note: reload() mints brand new class objects each time, so any code
    # that catches exceptions raised by this module must reference them via
    # `_client_module.SomeError` (looked up fresh at catch time), never via
    # a name imported once at the top of this file - a stale static import
    # will stop matching after the very next reload.
    try:
        importlib.reload(_client_module)
    except Exception as e:
        raise RuntimeError(f"client.py failed to reload (syntax error?): {e}") from e
    try:
        return _client_module.CodebaseClient(
            _client_module.resolve_project(project, require_project=require_project)
        )
    except _client_module.CodebaseConfigError as e:
        raise RuntimeError(str(e)) from None


@mcp.tool()
def list_tickets(status: str | None = None, assignee: str | None = None, project: str | None = None) -> list[dict]:
    """List tickets for the current project, optionally filtered by status name or assignee.

    Use list_statuses() first if you need to know the exact status name to filter on.
    Returns id, summary, status, priority, assignee, milestone, milestone_id, url
    for each ticket (not full descriptions). milestone is the milestone's name, or
    None if the ticket has no milestone.
    """
    tickets = _client(project).list_tickets(status=status, assignee=assignee)
    return [
        {
            "id": t.get("ticket_id"),
            "summary": t.get("summary"),
            "status": t.get("status", {}).get("name"),
            "priority": t.get("priority", {}).get("name"),
            "assignee": t.get("assignee"),
            "milestone": (t.get("milestone") or {}).get("name"),
            "milestone_id": t.get("milestone_id"),
            "url": t.get("url"),
        }
        for t in tickets
    ]


@mcp.tool()
def get_ticket(ticket_id: int, project: str | None = None) -> dict:
    """Get the full details of a single ticket, including its description.

    CodebaseHQ stores the description as the oldest note on the ticket
    (the comment added when it was filed), not as a field on the ticket
    resource itself - this fetches that note and adds it as `description`.
    The full note history is also included under `notes`, and the ticket's
    web link under `url`.
    """
    return _client(project).get_ticket(ticket_id)


@mcp.tool()
def list_statuses(project: str | None = None) -> dict:
    """List the valid status names for this project and their internal ids.

    Always call this before update_ticket_status() if you're not certain the
    status name you have in mind is spelled exactly as CodebaseHQ has it -
    status changes are rejected client-side if the name doesn't match one of these.
    """
    return _client(project).list_statuses()


@mcp.tool()
def refresh_statuses(project: str | None = None) -> dict:
    """Re-fetch the live status list from CodebaseHQ and rewrite .codebase/ids.json.

    ids.json is a cached snapshot that drifts as statuses are added, renamed,
    or reordered on the project's Kanban board. It refreshes itself when empty
    (list_statuses()) or when a write uses a status name it doesn't know, so
    call this only to force a re-sync, e.g. when list_statuses() still shows a
    status that has since been removed. Returns the refreshed name -> id map.
    """
    return _client(project).refresh_statuses()


@mcp.tool()
def list_ticket_types(project: str | None = None) -> dict:
    """List the valid ticket type names for this project and their internal ids.

    Ticket types are project-specific (this project's list is not the same as
    another project's) - always call this before create_ticket() if you're not
    certain the type name you have in mind is spelled exactly as CodebaseHQ has
    it. create_ticket() rejects an unrecognized name client-side rather than
    letting CodebaseHQ silently fall back to the project's default type.
    """
    return _client(project).list_ticket_types()


@mcp.tool()
def refresh_ticket_types(project: str | None = None) -> dict:
    """Re-fetch the live ticket-type list from CodebaseHQ and rewrite .codebase/ids.json.

    Same as refresh_statuses(): the cache refreshes itself when empty or when
    create_ticket() uses an unknown type name, so call this only to force a
    re-sync. Returns the refreshed name -> id map.
    """
    return _client(project).refresh_ticket_types()


@mcp.tool()
def list_users(project: str | None = None) -> list[dict]:
    """List all users on the account, with their ids, usernames, and names.

    Use this to resolve a username to the assignee_id that assign_ticket()
    needs - CodebaseHQ takes an id, not a username, when assigning a ticket.
    This is account-wide, not project-scoped (CodebaseHQ has no per-project
    users endpoint).
    """
    return _client(project, require_project=False).list_users()


@mcp.tool()
def list_milestones(project: str | None = None) -> list[dict]:
    """List milestones for the current project, with their ids, names, and status."""
    return _client(project).list_milestones()


@mcp.tool()
def list_activity(pages: int = 1, project_scoped: bool = True, project: str | None = None) -> list[dict]:
    """List recent activity (ticket notes/status changes, commits, deployments,
    etc.) as a single chronological feed, most recent first, 20 events per page.

    Use this for a ticket-hygiene sweep - e.g. scanning recent notes for an
    unanswered question from a PM/reporter - instead of calling get_ticket()
    on every open ticket individually. Each event's `text` is the plain-text
    note content (HTML stripped); `ticket_id` is parsed from the title when
    the event references a specific ticket, otherwise None. `pages` fetches
    further back in history (20 events each, capped at 10 pages/200 events
    per call). Set project_scoped=False for account-wide activity across
    every project you have access to, not just the current one.
    """
    return _client(project, require_project=project_scoped).list_activity(pages=pages, project_scoped=project_scoped)


@mcp.tool()
def add_ticket_note(ticket_id: int, note: str, project: str | None = None) -> dict:
    """Add a comment/note to a ticket without changing its status.

    Do not call this right before update_ticket_status() with the same note
    text to "explain" an upcoming status change - update_ticket_status()
    already posts its own note as part of the status-change event, so doing
    that creates a duplicate note with no way to delete it afterward. Only
    use this tool for a note with no status change attached (e.g. "PR
    opened" while the ticket stays In Progress).
    """
    return _client(project).add_note(ticket_id, note)


@mcp.tool()
def update_ticket_status(ticket_id: int, status: str, note: str, project: str | None = None) -> dict:
    """Change a ticket's status, with a required note explaining why.

    `status` must exactly match one of the names from list_statuses(). The
    change is verified by re-reading the ticket afterward; if CodebaseHQ
    accepted the write but the status didn't actually change, this raises
    rather than reporting success.

    `note` is posted as part of this same status-change event - don't call
    add_ticket_note() first with the same text, that creates a duplicate
    note (CodebaseHQ has no delete/edit-note API to clean it up afterward).
    """
    client = _client(project)
    try:
        return client.update_ticket_status(ticket_id, status, note)
    except _client_module.CodebaseAPIError as e:
        raise RuntimeError(str(e)) from None


@mcp.tool()
def assign_ticket(ticket_id: int, assignee_id: int, note: str, project: str | None = None) -> dict:
    """Assign a ticket to a user, with a required note explaining why.

    `assignee_id` must be a real user id - use list_users() to look one up
    from a username. The change is verified by re-reading the ticket
    afterward; if CodebaseHQ accepted the write but the assignee didn't
    actually change, this raises rather than reporting success.
    """
    client = _client(project)
    try:
        return client.assign_ticket(ticket_id, assignee_id, note)
    except _client_module.CodebaseAPIError as e:
        raise RuntimeError(str(e)) from None


@mcp.tool()
def set_ticket_milestone(ticket_id: int, milestone_id: int, note: str, project: str | None = None) -> dict:
    """Assign a ticket to a milestone, with a required note explaining why.

    `milestone_id` must be a real milestone id - use list_milestones() to
    look one up. The change is verified by re-reading the ticket afterward;
    if CodebaseHQ accepted the write but the milestone didn't actually
    change, this raises rather than reporting success.
    """
    client = _client(project)
    try:
        return client.set_ticket_milestone(ticket_id, milestone_id, note)
    except _client_module.CodebaseAPIError as e:
        raise RuntimeError(str(e)) from None


@mcp.tool()
def set_ticket_tags(ticket_id: int, tags: str, note: str, project: str | None = None) -> dict:
    """Set a ticket's tags, with a required note explaining why.

    `tags` is a single string as CodebaseHQ stores it (e.g. "W35" or a
    comma-separated "W35,urgent"), not a list. The change is verified by
    re-reading the ticket afterward; if CodebaseHQ accepted the write but
    the tags didn't actually change, this raises rather than reporting
    success.
    """
    client = _client(project)
    try:
        return client.set_ticket_tags(ticket_id, tags, note)
    except _client_module.CodebaseAPIError as e:
        raise RuntimeError(str(e)) from None


@mcp.tool()
def create_ticket(
    ticket_type: str,
    summary: str,
    description: str | None = None,
    status: str | None = None,
    project: str | None = None,
) -> dict:
    """Create a new ticket in the current project.

    `ticket_type` must exactly match one of the names from
    list_ticket_types() - ticket types are project-specific, not a fixed
    global list. An unrecognized name is rejected client-side rather than
    silently creating the ticket as CodebaseHQ's own default type. `status`,
    if given, must exactly match one of the names from list_statuses() -
    omit it to let CodebaseHQ apply its project default. `description`
    becomes the ticket's first note, same as get_ticket() reads it back.
    """
    client = _client(project)
    try:
        return client.create_ticket(summary, description=description, ticket_type=ticket_type, status=status)
    except (ValueError, _client_module.CodebaseAPIError) as e:
        raise RuntimeError(str(e)) from None


@mcp.tool()
def list_projects() -> list[dict]:
    """List the CodebaseHQ projects these credentials can see: name, permalink
    and status. Pass a permalink as `project` to the other tools.
    """
    return [
        {"name": p.get("name"), "permalink": p.get("permalink"), "status": p.get("status")}
        for p in _client(require_project=False).list_projects()
    ]


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
