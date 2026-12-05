"""Checks the icon a plugin repository ships, at the exact commit the index pins.

An icon is a square PNG, 64 to 512 pixels wide and at most 64 KiB. SVG is refused: it can carry scripts.
"""

import hashlib
import struct

import github

MAX_ICON = 64 << 10
MIN_SIDE, MAX_SIDE = 64, 512
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DEFAULT_PATH = "icon.png"


class IconError(Exception):
    pass


def pinned_icon(repo: str, commit: str, path: str | None) -> dict | None:
    """Returns the icon entry for repo at commit, or None when the default icon.png is absent."""
    data = read_file(repo, commit, path or DEFAULT_PATH)
    if data is None:
        if path:
            raise IconError(f"{repo} has no {path} at {commit[:12]}")
        return None
    check_png(data)
    return {"url": f"https://raw.githubusercontent.com/{repo}/{commit}/{path or DEFAULT_PATH}",
            "sha256": hashlib.sha256(data).hexdigest()}


def check_png(data: bytes):
    if len(data) > MAX_ICON:
        raise IconError(f"the icon is over {MAX_ICON >> 10} KiB")
    if not data.startswith(PNG_SIGNATURE) or data[12:16] != b"IHDR":
        raise IconError("the icon must be a PNG file")
    width, height = struct.unpack(">II", data[16:24])
    if width != height or not MIN_SIDE <= width <= MAX_SIDE:
        raise IconError(f"the icon must be square, {MIN_SIDE} to {MAX_SIDE} pixels wide; it is {width}x{height}")


def read_file(repo: str, commit: str, path: str) -> bytes | None:
    try:
        return github.raw(repo, commit, path, MAX_ICON)
    except github.GitHubError as err:
        raise IconError(str(err))


def head_commit(repo: str) -> str:
    try:
        sha = github.commit(repo, "HEAD")
    except github.GitHubError as err:
        raise IconError(str(err))
    if not sha:
        raise IconError(f"could not read the latest commit of {repo}")
    return sha
