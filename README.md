<div align="center">

# ✅ CodebaseHQ for Claude

**Ask Claude about your tickets in plain English. No more clicking around CodebaseHQ.**

[![Download for Claude Desktop](https://img.shields.io/badge/Download-for%20Claude%20Desktop-D97757?style=for-the-badge&logo=claude&logoColor=white)](https://github.com/nym1k/claude-codebasehq-mcp/releases/latest/download/codebasehq.mcpb)

![Latest release](https://img.shields.io/github/v/release/nym1k/claude-codebasehq-mcp?label=latest&color=555)
![Windows and macOS](https://img.shields.io/badge/works%20on-Windows%20%7C%20macOS-555)

</div>

---

## ✨ What you can ask

Once it's installed, just talk to Claude:

> 💬 *"What's still open on the website redesign project?"*

> 💬 *"Show me ticket 42 and summarise the conversation so far."*

> 💬 *"Which tickets are assigned to me and in progress?"*

> 💬 *"Add a note to ticket 42 saying the new designs are ready for review."*

> 💬 *"Create a bug ticket: the contact form doesn't send on mobile."*

> 💬 *"Has anyone asked us a question on a ticket this week that we haven't answered?"*

Claude finds the right project, reads the tickets and does the clicking for you. Anything that changes a ticket (a note, a new status, a new ticket) happens in CodebaseHQ for real, so the rest of the team sees it straight away.

## 🚀 Set up in 4 steps

No coding, no terminal, nothing else to install. Takes about two minutes.

| | |
|---|---|
| **1️⃣ Download** | Click the orange **Download** button above. You get a file called `codebasehq.mcpb`. |
| **2️⃣ Find your API details** | In CodebaseHQ, open your profile page and find **API credentials**. Just below the key it says whether API access is enabled: if it isn't, turn it on, or the key won't work. Keep this tab open. |
| **3️⃣ Install** | Double-click `codebasehq.mcpb`. Claude Desktop opens and asks to install **CodebaseHQ**. It warns that the developer is unverified: that's expected for this extension and safe to accept ([why?](#-questions)). Click **Install**. |
| **4️⃣ Fill in the form** | **Account:** the first part of your CodebaseHQ address (for `example.codebasehq.com`, type `example`).<br>**API username** and **API key:** copy them from step 2. The username works with or without the account in front (`jane-smith` or `example/jane-smith`). |

🎉 **That's it.** Start a new chat and ask *"list my CodebaseHQ projects"* to check it's working. The very first time can take a little longer while it gets ready.

## 🙋 Questions

<details>
<summary><b>Is my API key safe?</b></summary>
<br>
Your key is stored by Claude Desktop on your own computer and is only ever sent to CodebaseHQ. Never paste it into a chat, though: the install form is the only place it belongs.
</details>

<details>
<summary><b>Why does Claude Desktop say "unknown developer"?</b></summary>
<br>
Claude Desktop shows that warning for any extension that hasn't been signed with a paid publisher certificate, and this one hasn't. It's a reminder to install extensions only from people you trust, not a sign that anything is wrong.<br><br>It's safe to install: all of its code is public on this page, it only talks to CodebaseHQ, and it only reads or changes tickets when you ask Claude to and approve the request. Download it from this page and you're getting the real thing.
</details>

<details>
<summary><b>How do I tell Claude which project I mean?</b></summary>
<br>
Just name it the way you normally would ("the website redesign", "Proteus"). Claude looks up the project list and picks the match. If two projects sound alike, it will ask.
</details>

<details>
<summary><b>Can Claude change things without me knowing?</b></summary>
<br>
Claude Desktop asks for your permission before it uses a tool, so you can see what it's about to do. Reading tickets is harmless; for notes, status changes and new tickets, check the wording before you approve.
</details>

<details>
<summary><b>How do I update to a new version?</b></summary>
<br>
The <b>latest</b> badge at the top of this page shows the newest version, and <a href="https://github.com/nym1k/claude-codebasehq-mcp/releases">the releases page</a> says what changed in each one. To update, click the Download button again and double-click the new file. If it asks for your details again, fill in the form the same way as before.
</details>

<details>
<summary><b>It's not working</b></summary>
<br>
Check the three details in the form first: in Claude Desktop, open <b>Settings</b> and find <b>CodebaseHQ</b> under extensions. Most problems are a typo in the account name or a key copied with a missing character. If Claude says CodebaseHQ refused access (an error 401 or "access denied"), check that your CodebaseHQ profile says API access is enabled (just below the API key), and that you have the latest version (see above). If it's still stuck, ask whoever shared this with you (and never send them your API key).
</details>

---

<details>
<summary>🛠️ <b>For developers</b></summary>

### What it is

An MCP server (Python, FastMCP over stdio) for the CodebaseHQ API: list, read and create tickets, add notes, change status, assign, and set milestones and tags. Every tool takes an optional `project` (the project's permalink; `list_projects` shows them). Without it, the project comes from the nearest `.codebase/config`.

### Claude Code (CLI)

Credentials go in `~/.codebasehq`:

```
CODEBASE_ACCOUNT=your-account
CODEBASE_USERNAME=your-api-username
CODEBASE_API_KEY=your-api-key
```

Each repo's `.codebase/config` holds `CODEBASE_PROJECT=<permalink>`. Add the server with:

```
claude mcp add codebasehq -- uvx --from git+https://github.com/nym1k/claude-codebasehq-mcp codebasehq-mcp
```

Environment variables override `~/.codebasehq`. Credentials are trimmed, and the username works with or without the `account/` prefix. Outside a repo, status and ticket-type ids are cached in `~/.cache/codebasehq-mcp/`; a corrupt cache file is ignored and refetched.

Only GET requests are retried on network errors. Writes are sent once, because a timed-out note may still have been saved and CodebaseHQ notes can't be deleted.

### Building and releasing the Desktop extension

Bump `version` in `manifest.json` and `pyproject.toml`, then:

```
npx @anthropic-ai/mcpb pack . dist/codebasehq.mcpb
gh release create v<version> dist/codebasehq.mcpb
```

`.mcpbignore` keeps local files out of the bundle. The Download button always points at the latest release.

### Tests

```
python tests/test_resolve_project.py
```

An offline self-check covering project and credential lookup, pasted credentials, the id cache, and the retry rule. It prints `ok`.

</details>
