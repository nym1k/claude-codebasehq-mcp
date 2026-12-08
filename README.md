# codebasehq-mcp

An MCP server that lets Claude read and update CodebaseHQ tickets: list, read, create, add notes, change status, assign, set milestones and tags.

Each tool takes an optional `project` argument, the project's permalink (`list_projects` shows them). Inside a repo with a `.codebase/config`, the project is picked up from there instead.

## Set up in Claude Desktop (Windows)

1. **Install uv** (runs the server). Open PowerShell and run:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. **Get repo access.** The repo is private: ask Ross to add you, and make sure Git for Windows is installed and signed in to GitHub (the first `git clone` of any private repo will prompt you).

3. **Find your CodebaseHQ API credentials** on your CodebaseHQ profile page: the account name, your API username and your API key.

4. **Add the server to Claude Desktop.** In Claude Desktop, open Settings, then Developer, then Edit Config. Add this to `claude_desktop_config.json` (replace `YOUR-NAME` and the three credential values):

   ```json
   {
     "mcpServers": {
       "codebasehq": {
         "command": "C:\\Users\\YOUR-NAME\\.local\\bin\\uvx.exe",
         "args": [
           "--from",
           "git+https://github.com/nym1k/claude-codebasehq-mcp",
           "codebasehq-mcp"
         ],
         "env": {
           "CODEBASE_ACCOUNT": "your-account",
           "CODEBASE_USERNAME": "your-api-username",
           "CODEBASE_API_KEY": "your-api-key"
         }
       }
     }
   }
   ```

   If the file already has an `mcpServers` section, add the `codebasehq` entry inside it.

5. **Restart Claude Desktop** (quit it fully from the system tray, then reopen). Ask "list my CodebaseHQ projects" to check it works.

The API key is stored in that config file on your machine only. Never paste it into a chat.

## Using it

Name the project in the conversation, e.g. "show the open tickets on protected-planet-support-and-maintenance". If you only know the project's display name, Claude can look up its permalink with `list_projects`.

To get the latest version after an update, restart Claude Desktop; if it still runs the old one, run `uv cache clean codebasehq-mcp` in PowerShell first.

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
