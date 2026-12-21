"""Offline checks for resolve_project. Run: python tests/test_resolve_project.py"""

import os
import tempfile
from pathlib import Path

from codebasehq_mcp import client as client_mod
from codebasehq_mcp.client import CodebaseClient, CodebaseConfigError, resolve_project

CREDS = {"CODEBASE_ACCOUNT": "acct", "CODEBASE_USERNAME": "me", "CODEBASE_API_KEY": "k"}


def main():
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as norepo:
        os.environ["HOME"] = os.environ["USERPROFILE"] = home
        for k in (*CREDS, "CODEBASE_PROJECT"):
            os.environ.pop(k, None)

        repo = Path(home) / "repo"
        (repo / ".codebase").mkdir(parents=True)
        (repo / ".codebase" / "config").write_text("CODEBASE_PROJECT=repo-proj\n")

        # No credentials anywhere
        try:
            resolve_project("p", cwd=norepo)
            raise AssertionError("expected missing credentials")
        except CodebaseConfigError as e:
            assert "Missing credentials" in str(e)

        os.environ.update(CREDS)  # Desktop: credentials from env block

        # Desktop: no repo, no project -> clear error; explicit project works
        try:
            resolve_project(cwd=norepo)
            raise AssertionError("expected no-project error")
        except CodebaseConfigError as e:
            assert "Pass `project`" in str(e)
        cp = resolve_project("board-a", cwd=norepo)
        assert cp.project == "board-a" and cp.api_key == "k"
        assert cp.ids_path == Path(home) / ".cache" / "codebasehq-mcp" / "board-a.json"

        # Account-level call needs no project
        assert resolve_project(cwd=norepo, require_project=False).project == ""

        # Permalink goes into URLs and file names, so reject anything else
        for bad in ("../x", "a/b", "a b"):
            try:
                resolve_project(bad, cwd=norepo)
                raise AssertionError(f"accepted {bad!r}")
            except CodebaseConfigError:
                pass

        # CLI: repo config still wins when no project given, cache stays in repo
        cp = resolve_project(cwd=repo)
        assert cp.project == "repo-proj" and cp.ids_path == (repo / ".codebase" / "ids.json").resolve()
        # Other project from inside a repo uses the user cache, not the repo's
        assert resolve_project("other", cwd=repo).ids_path.parent.name == "codebasehq-mcp"

        # Env vars override ~/.codebasehq
        Path(home, ".codebasehq").write_text("CODEBASE_API_KEY=file\n")
        assert resolve_project("p", cwd=norepo).api_key == "k"
        os.environ.pop("CODEBASE_API_KEY")
        assert resolve_project("p", cwd=norepo).api_key == "file"

        # Pasted credentials: spaces, full address, profile's account/username
        os.environ.update(CODEBASE_ACCOUNT=" https://acct.codebasehq.com/ ",
                          CODEBASE_USERNAME="acct/me ", CODEBASE_API_KEY=" k\n")
        cp = resolve_project("p", cwd=norepo)
        assert (cp.account, cp.username, cp.api_key) == ("acct", "me", "k"), cp
        os.environ.update(CREDS)
        os.environ.pop("CODEBASE_API_KEY")

        # A half-written id cache loads as empty instead of breaking the project
        cp = resolve_project("p", cwd=norepo)
        cp.ids_path.parent.mkdir(parents=True, exist_ok=True)
        cp.ids_path.write_text('{"statuses": {"Ne')
        assert resolve_project("p", cwd=norepo).statuses == {}

        # A timed-out write is not retried (it may have landed); a read is
        calls = []

        def timeout(req, timeout):
            calls.append(req.get_method())
            raise TimeoutError

        client_mod.urllib.request.urlopen, client_mod.time.sleep = timeout, lambda s: None
        c = CodebaseClient(cp)
        for method, expected in (("POST", 1), ("GET", 3)):
            calls.clear()
            try:
                c._request(method, "/tickets/1/notes", {} if method == "POST" else None)
                raise AssertionError("expected timeout")
            except TimeoutError:
                pass
            assert calls == [method] * expected, (method, calls)
    print("ok")


if __name__ == "__main__":
    main()
