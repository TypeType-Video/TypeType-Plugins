"""Reuses what a trusted revision of the index already checked.

A pull request is checked against its target branch and a push against the commit before it. An entry file that is
the same there keeps the entry that revision lists, and a changed entry keeps the releases it already listed from the
same repository. Only new entries and versions reach the GitHub API, and the generated files of an unchanged entry
cannot be edited by hand.
"""

import json
import pathlib
import subprocess


class BaseIndex:
    def __init__(self, root: pathlib.Path, rev: str | None):
        self.root, self.rev = root, rev
        self.entries = {}
        for tier in ("official", "community") if rev else ():
            text = self.show(f"index/{tier}.json")
            for plugin in json.loads(text).get("plugins", []) if text else []:
                self.entries[(tier, plugin["id"])] = plugin

    def show(self, path: str) -> str | None:
        res = subprocess.run(["git", "show", f"{self.rev}:{path}"], cwd=self.root, capture_output=True, text=True)
        return res.stdout if res.returncode == 0 else None

    def unchanged(self, path: pathlib.Path, tier: str, plugin_id: str) -> dict | None:
        """Returns the entry the base lists when the entry file did not change since."""
        prev = self.entries.get((tier, plugin_id))
        if prev and self.show(path.relative_to(self.root).as_posix()) == path.read_text():
            return prev
        return None

    def releases(self, tier: str, plugin_id: str, repository: str) -> dict[str, dict]:
        prev = self.entries.get((tier, plugin_id))
        if not prev or prev.get("repository") != repository:
            return {}
        return {r["version"]: r for r in prev.get("versions", [])}
