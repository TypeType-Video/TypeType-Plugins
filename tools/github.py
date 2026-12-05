"""Reads public GitHub data without a token, because a pull request from a fork gets no CI secret.

Commits come from git and files from raw.githubusercontent.com. Only the license, the releases and the attestations
need the REST API, which allows 60 anonymous requests an hour; GH_TOKEN, when set, lifts that limit.
"""

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request

import snappy

API = "https://api.github.com/"
MAX_JSON = 8 << 20


class GitHubError(Exception):
    pass


def api(path: str) -> dict | None:
    """Returns the JSON answer for path, or None when GitHub has no such resource for this caller."""
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token := os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        data = fetch(API + path, MAX_JSON, headers)
    except urllib.error.HTTPError as err:
        if err.code in (403, 429) and err.headers.get("x-ratelimit-remaining") == "0":
            raise GitHubError("the GitHub API limit is reached: set GH_TOKEN or try again in an hour")
        raise GitHubError(f"GitHub answered {err.code} for {path}")
    return None if data is None else json.loads(data)


def fetch(url: str, limit: int, headers: dict | None = None) -> bytes | None:
    """Downloads url, at most limit bytes, or returns None when it does not exist."""
    if not url.startswith("https://"):
        raise GitHubError(f"{url} is not https")
    req = urllib.request.Request(url, headers={"User-Agent": "typetype-plugins-index", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            data = res.read(limit + 1)
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise
    if len(data) > limit:
        raise GitHubError(f"{url} is over {limit >> 10} KiB")
    return data


def raw(repo: str, commit: str, path: str, limit: int) -> bytes | None:
    try:
        return fetch(f"https://raw.githubusercontent.com/{repo}/{commit}/{urllib.parse.quote(path)}", limit)
    except urllib.error.HTTPError as err:
        raise GitHubError(f"could not read {path} of {repo}: {err.code}")


def commit(repo: str, ref: str) -> str | None:
    """Returns the commit ref points to, following an annotated tag, or None when the ref does not exist."""
    res = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}.git", ref, f"{ref}^{{}}"],
                         capture_output=True, text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if res.returncode != 0:
        raise GitHubError(f"could not read {repo}: {res.stderr.strip().splitlines()[-1:]}")
    refs = dict(reversed(line.split("\t")) for line in res.stdout.splitlines() if "\t" in line)
    return refs.get(f"{ref}^{{}}") or refs.get(ref)


def attestation_bundles(repo: str, sha256: str) -> list[dict]:
    """Returns the Sigstore bundles GitHub stores for a file of repo, to verify offline."""
    answer = api(f"repos/{repo}/attestations/sha256:{sha256}") or {}
    bundles = []
    for att in answer.get("attestations", []):
        if att.get("bundle"):
            bundles.append(att["bundle"])
            continue
        try:
            data = fetch(att.get("bundle_url") or "", MAX_JSON)
        except urllib.error.HTTPError as err:
            raise GitHubError(f"could not download an attestation of {repo}: {err.code}")
        if data is None:
            continue
        if urllib.parse.urlparse(att["bundle_url"]).path.endswith(".sn"):
            try:
                data = snappy.decode(data)
            except snappy.SnappyError as err:
                raise GitHubError(f"an attestation of {repo} is not valid snappy data: {err}")
        bundles.append(json.loads(data))
    return bundles
