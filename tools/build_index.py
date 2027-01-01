#!/usr/bin/env python3
"""Builds index/official.json, index/community.json and the plugin tables of README.md from the entry files.

Every release of a service plugin is checked before it is listed: a public repository under a free license, a
GitHub release with one .wasm file, a build attestation that ties that file to the tagged commit, a manifest the
TypeType engine accepts with the entry id and version, and manifest tests that pass. The index pins the sha256 and
commit, so a server installs exactly what was checked here.
"""

import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.error
from datetime import datetime

import github
from base_index import BaseIndex
from plugin_icon import DEFAULT_PATH, IconError, head_commit, pinned_icon

ROOT = pathlib.Path(__file__).resolve().parent.parent
TIERS = {"official": ["official", "integrations"], "community": ["community"]}
ID_RE = re.compile(r"^[a-z0-9]+(\.[a-z0-9-]+){2,}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
REPO_RE = re.compile(r"^https://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)$")
FREE_LICENSES = {
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later", "AGPL-3.0-only", "AGPL-3.0-or-later",
    "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "MPL-2.0", "EUPL-1.2", "MIT", "MIT-0",
    "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "0BSD", "Unlicense",
}
MAX_WASM = 32 << 20


class EntryError(Exception):
    pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tool", default="typetype-plugin", help="path to the typetype-plugin command")
    ap.add_argument("--check", action="store_true", help="fail if the generated files are not up to date")
    ap.add_argument("--local", action="append", default=[], metavar="ID@VERSION=FILE:URL",
                    help="use a local build instead of the GitHub release, for testing an index before a release")
    ap.add_argument("--reuse", metavar="REV", help="keep what the index at this git revision already checked")
    ap.add_argument("--out", type=pathlib.Path, help="write only the index files, into this directory")
    args = ap.parse_args()
    local = {}
    for spec in args.local:
        key, _, rest = spec.partition("=")
        path, _, url = rest.partition(":")
        local[key] = (pathlib.Path(path), url)
    base = BaseIndex(ROOT, args.reuse)
    out, errors = {}, []
    for tier, dirs in TIERS.items():
        plugins = []
        for d in dirs:
            for f in sorted((ROOT / d).glob("*.toml")):
                try:
                    plugins.append(build_entry(f, tier, args, local, base))
                except (EntryError, IconError, github.GitHubError) as e:
                    errors.append(f"{f.relative_to(ROOT)}: {e}")
        out[tier] = sorted(plugins, key=lambda p: p["id"])
    seen = {}
    for tier, plugins in out.items():
        for p in plugins:
            if p["id"] in seen:
                errors.append(f"{p['id']} is listed twice ({seen[p['id']]} and {tier})")
            seen[p["id"]] = tier
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    index_dir = args.out or ROOT / "index"
    files = {index_dir / f"{tier}.json": render_index(plugins) for tier, plugins in out.items()}
    if not args.out:
        files[ROOT / "README.md"] = render_readme((ROOT / "README.md").read_text(), out)
    stale = [p for p, text in files.items() if not p.exists() or p.read_text() != text]
    if args.check:
        for p in stale:
            print(f"{p} is not up to date: run tools/build_index.py", file=sys.stderr)
        return 1 if stale else 0
    for p in stale:
        p.parent.mkdir(exist_ok=True)
        p.write_text(files[p])
        print(f"wrote {p}")
    return 0


def build_entry(path: pathlib.Path, tier: str, args, local, base: BaseIndex) -> dict:
    with path.open("rb") as fh:
        try:
            e = tomllib.load(fh)
        except tomllib.TOMLDecodeError as err:
            raise EntryError(f"not valid TOML: {err}")
    known = {"id", "name", "description", "category", "repository", "author", "license", "homepage", "link",
             "icon", "versions"}
    if unknown := set(e) - known:
        raise EntryError(f"unknown fields: {', '.join(sorted(unknown))}")
    for field in ("id", "name", "description", "category", "repository", "author", "license"):
        if not isinstance(e.get(field), str) or not e[field].strip():
            raise EntryError(f"{field} is required")
    if not ID_RE.match(e["id"]):
        raise EntryError("id must be a reversed domain name, such as org.example.myservice")
    if path.stem != e["id"].rsplit(".", 1)[-1]:
        raise EntryError(f"the file must be named {e['id'].rsplit('.', 1)[-1]}.toml")
    if not local and (prev := base.unchanged(path, tier, e["id"])):
        return prev
    if e["license"] not in FREE_LICENSES:
        raise EntryError(f"license {e['license']} is not in the accepted free licenses")
    m = REPO_RE.match(e["repository"])
    if not m:
        raise EntryError("repository must be https://github.com/<owner>/<repo>")
    repo = m.group(1)
    check_repository(repo, e["license"])
    entry = {k: e[k] for k in ("id", "name", "description", "category", "repository", "author", "license")}
    for k in ("homepage", "link"):
        if e.get(k):
            if not str(e[k]).startswith("https://"):
                raise EntryError(f"{k} must be an https link")
            entry[k] = e[k]
    if e["category"] == "integration":
        if tier != "official" or e.get("versions"):
            raise EntryError("an integration is an official entry with a link and no versions")
        if "link" not in entry:
            raise EntryError("an integration needs a link")
        return with_icon(entry, repo, integration_commit(e["id"], repo, e.get("icon")), e.get("icon"))
    if e["category"] not in ("service", "account"):
        raise EntryError("category must be service, account or integration")
    versions = e.get("versions") or []
    if not versions or not all(isinstance(v, dict) and VERSION_RE.match(str(v.get("version", ""))) for v in versions):
        raise EntryError('versions must list at least one [[versions]] version = "x.y.z"')
    checked = base.releases(tier, e["id"], e["repository"])
    releases = [build_release(e["id"], repo, str(v["version"]), tier, args, local, checked) for v in versions]
    if e["category"] == "account" and any(
            not {"playback", "audio"} & set(r["manifest"].get("capabilities", [])) for r in releases):
        raise EntryError("an account plugin must receive playback or sound in every version")
    entry["versions"] = sorted(releases, key=lambda r: [int(x) for x in r["version"].split(".")], reverse=True)
    return with_icon(entry, repo, entry["versions"][0]["commit"] or head_commit(repo), e.get("icon"))


def with_icon(entry: dict, repo: str, commit: str, path) -> dict:
    if path is not None and (not isinstance(path, str) or not path.endswith(".png")):
        raise EntryError("icon must be the path of a .png file in the repository")
    try:
        icon = pinned_icon(repo, commit, path)
    except IconError as err:
        raise EntryError(str(err))
    if icon:
        entry["icon"] = icon
    return entry


def integration_commit(plugin_id: str, repo: str, path) -> str:
    """An integration has no release, so its icon stays at the commit the index already pins and a later commit to
    its repository does not make the index stale. Only an integration without that pin takes the latest commit."""
    index = ROOT / "index" / "official.json"
    prefix = f"https://raw.githubusercontent.com/{repo}/"
    for p in json.loads(index.read_text()).get("plugins", []) if index.exists() else []:
        url = (p.get("icon") or {}).get("url", "")
        commit, _, pinned = url.removeprefix(prefix).partition("/")
        if p["id"] == plugin_id and url.startswith(prefix) and pinned == (path or DEFAULT_PATH):
            return commit
    return head_commit(repo)


def check_repository(repo: str, license_id: str):
    info = github.api(f"repos/{repo}")
    if info is None or info.get("private"):
        raise EntryError(f"{repo} is not a public repository; the source of a listed plugin must be public")
    spdx = ((info.get("license") or {}).get("spdx_id") or "").removesuffix("-only").removesuffix("-or-later")
    if spdx and license_id.removesuffix("-only").removesuffix("-or-later") != spdx:
        raise EntryError(f"{repo} is licensed {spdx} on GitHub, not {license_id}")


def build_release(plugin_id: str, repo: str, version: str, tier: str, args, local, checked: dict) -> dict:
    tag = f"v{version}"
    if f"{plugin_id}@{version}" not in local and version in checked:
        return checked[version]
    with tempfile.TemporaryDirectory() as tmp:
        if f"{plugin_id}@{version}" in local:
            path, url = local[f"{plugin_id}@{version}"]
            data = path.read_bytes()
            commit, published, attestation = "", 0, ""
            if tier != "official":
                raise EntryError("a community plugin is always checked from its GitHub release")
        else:
            rel = github.api(f"repos/{repo}/releases/tags/{tag}")
            if rel is None:
                raise EntryError(f"{repo} has no release {tag}")
            wasm = [a for a in rel.get("assets", []) if a["name"].endswith(".wasm")]
            if len(wasm) != 1:
                raise EntryError(f"release {tag} of {repo} must have exactly one .wasm file")
            url = wasm[0]["browser_download_url"]
            data = download(url)
            commit = github.commit(repo, f"refs/tags/{tag}")
            if not commit:
                raise EntryError(f"{repo} has no tag {tag}")
            published = int(datetime.fromisoformat(rel["published_at"].replace("Z", "+00:00")).timestamp() * 1000)
        path = pathlib.Path(tmp) / "plugin.wasm"
        path.write_bytes(data)
        if commit:
            attestation = verify_attestation(path, repo, commit, hashlib.sha256(data).hexdigest())
        manifest = json.loads(run([args.tool, "validate", str(path)]))["manifest"]
        if manifest.get("id") != plugin_id or manifest.get("version") != version:
            raise EntryError(f"{tag}: the plugin says {manifest.get('id')} {manifest.get('version')}")
        run([args.tool, "test", str(path)])
    release = {"version": version, "api": manifest["api"], "wasm": url, "sha256": hashlib.sha256(data).hexdigest(),
               "commit": commit, "publishedAt": published, "manifest": manifest}
    if attestation:
        release["attestation"] = attestation
    return release


def verify_attestation(path: pathlib.Path, repo: str, commit: str, sha256: str) -> str:
    bundles = github.attestation_bundles(repo, sha256)
    if not bundles:
        raise EntryError(f"{repo} has no build attestation for this file")
    bundle = path.with_name("attestations.jsonl")
    bundle.write_text("".join(json.dumps(b) + "\n" for b in bundles))
    out = json.loads(run(["gh", "attestation", "verify", str(path), "--repo", repo, "--bundle", str(bundle),
                          "--format", "json"]))
    for att in out:
        cert = att.get("verificationResult", {}).get("signature", {}).get("certificate", {})
        if cert.get("sourceRepositoryDigest") == commit and cert.get("sourceRepositoryURI") == f"https://github.com/{repo}":
            return f"https://github.com/{repo}/attestations"
    raise EntryError(f"no build attestation ties this file to {repo} at {commit}")


def download(url: str) -> bytes:
    try:
        data = github.fetch(url, MAX_WASM)
    except urllib.error.HTTPError as err:
        raise EntryError(f"could not download {url}: {err.code}")
    if data is None:
        raise EntryError(f"{url} does not exist")
    return data


def run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise EntryError(f"{' '.join(cmd[:3])}: {(res.stderr or res.stdout).strip().splitlines()[-1:]}")
    return res.stdout


def render_index(plugins: list[dict]) -> str:
    return json.dumps({"version": 1, "plugins": plugins}, indent=2, ensure_ascii=False) + "\n"


def render_readme(readme: str, out: dict) -> str:
    def table(rows):
        if not rows:
            return "None yet.\n"
        lines = ["| Name | Description | Latest | Source |", "| --- | --- | --- | --- |"]
        for p in rows:
            latest = p["versions"][0]["version"] if p.get("versions") else "-"
            lines.append(f"| {p['name']} | {p['description']} | {latest} | [{p['repository'].removeprefix('https://github.com/')}]({p['repository']}) |")
        return "\n".join(lines) + "\n"

    services = [p for p in out["official"] if p["category"] == "service"]
    integrations = [p for p in out["official"] if p["category"] == "integration"]
    body = (f"### Official services\n\n{table(services)}\n### Official integrations\n\n{table(integrations)}\n"
            f"### Community services\n\n{table(out['community'])}")
    start, end = "<!-- plugins:start -->\n", "<!-- plugins:end -->"
    head, _, rest = readme.partition(start)
    _, _, tail = rest.partition(end)
    return f"{head}{start}{body}{end}{tail}"


if __name__ == "__main__":
    sys.exit(main())
