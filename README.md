# codebasehq-mcp

An MCP server that lets Claude read and update CodebaseHQ tickets: list, read, create, add notes, change status, assign, set milestones and tags.

Each tool takes an optional `project` argument, the project's permalink (`list_projects` shows them). Inside a repo with a `.codebase/config`, the project is picked up from there instead.

## Set up in Claude Desktop

You need two things: the extension file, [codebasehq.mcpb](https://github.com/nym1k/claude-codebasehq-mcp/releases/latest/download/codebasehq.mcpb) (click to download) and your CodebaseHQ API details. Nothing else to install.

1. **Find your API details.** In CodebaseHQ, open your profile page and find the API credentials section. Keep it open: you need the API username and API key from there.
2. **Install the extension.** Double-click the downloaded `codebasehq.mcpb`. Claude Desktop opens and asks you to install CodebaseHQ: click Install.
3. **Fill in the form** that appears:
   - CodebaseHQ account: the first part of your CodebaseHQ address (for `example.codebasehq.com`, enter `example`)
   - API username and API key: copied from step 1
4. **Check it works.** Start a new chat and ask "list my CodebaseHQ projects".

Your API key is stored by Claude Desktop on your computer only. Never paste it into a chat.

To update, download `codebasehq.mcpb` again from the same link, double-click it and install again.

## Using it

Name the project in the conversation, e.g. "show the open tickets on the website redesign project". Claude looks up the project with `list_projects` and uses it from there.

## Building and releasing the extension

```
npx @anthropic-ai/mcpb pack . dist/codebasehq.mcpb
```

Bump `version` in `manifest.json` (and `pyproject.toml`) first. `.mcpbignore` keeps local and Claude files out of the bundle. Then publish it:

```
gh release create v<version> dist/codebasehq.mcpb
```

The download link above always points at the latest release.

## Set up in Claude Code (CLI)

Credentials go in `~/.codebasehq`:

```
CODEBASE_ACCOUNT=your-account
CODEBASE_USERNAME=your-api-username
CODEBASE_API_KEY=your-api-key
```

Each repo's `.codebase/config` holds `CODEBASE_PROJECT=<permalink>`, so the project comes from the repo you're in. Add the server with `claude mcp add codebasehq -- uvx --from git+https://github.com/nym1k/claude-codebasehq-mcp codebasehq-mcp`.

Environment variables override `~/.codebasehq`. Outside a repo, status and ticket-type ids are cached in `~/.cache/codebasehq-mcp/`.

## Tests

```
python tests/test_resolve_project.py
```
