"""Small git helpers; every failure raises with git's own message."""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path


def git(repo: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def show(repo: Path, rev: str, path: str) -> bytes | None:
    done = subprocess.run(["git", "-C", str(repo), "show", f"{rev}:{path}"], capture_output=True)
    return done.stdout if done.returncode == 0 else None


def history(repo: Path, path: str) -> list[str]:
    """Commits on the current branch's first-parent line that touched path,
    oldest first. Following first parents, a merged line's records arrive in
    the merge commit, after the branch's own earlier versions."""
    out = git(repo, "rev-list", "--first-parent", "--reverse", "HEAD", "--", path, check=False)
    return [line for line in out.split() if line]


def is_merge(repo: Path, commit: str) -> bool:
    return len(git(repo, "rev-list", "--parents", "-n", "1", commit).split()) > 2


def committed_at(repo: Path, path: str) -> int:
    """When a path was last committed (Unix seconds), or 0 if it never was."""
    out = git(repo, "log", "-1", "--format=%ct", "--", path, check=False).strip()
    return int(out) if out else 0


def has_head(repo: Path) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", "HEAD"],
                          capture_output=True).returncode == 0


@lru_cache(maxsize=4)
def _file_history(repo: str, head: str) -> dict[str, list[tuple[str, int, str]]]:
    out = git(Path(repo), "-c", "core.quotepath=off", "log", "--first-parent",
              "--diff-merges=first-parent", "--name-only", "--format=%x00%H%x09%ct%x09%s", head)
    index: dict[str, list[tuple[str, int, str]]] = {}
    for block in out.split("\x00")[1:]:
        header, _, names = block.partition("\n")
        sha, when, subject = header.split("\t", 2)
        for name in names.splitlines():
            if name.strip():
                index.setdefault(name.strip(), []).append((sha, int(when), subject))
    return index


def file_history(repo: Path) -> dict[str, list[tuple[str, int, str]]]:
    """Every file's commits on the current branch's own (first-parent) line,
    newest first, as (commit, when, subject): one walk of the history, kept
    until HEAD moves. A page that asks about a hundred files must not start a
    hundred gits, each walking the history again; that took the dashboard two
    minutes to draw."""
    head = head_of(repo)
    return _file_history(str(repo), head) if head else {}


def head_of(repo: Path) -> str:
    """The commit HEAD is at, read from git's own files: no process to start,
    so it can be asked for every file on a page, and it is never stale."""
    gitdir = repo / ".git"
    if gitdir.is_file():  # a worktree: its .git names the real folder
        gitdir = (repo / gitdir.read_text().removeprefix("gitdir:").strip()).resolve()
    try:
        head = (gitdir / "HEAD").read_text().strip()
    except OSError:
        return ""
    if not head.startswith("ref:"):
        return head
    ref = head.removeprefix("ref:").strip()
    common = gitdir
    if (gitdir / "commondir").is_file():
        common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
    for folder in (gitdir, common):
        if (folder / ref).is_file():
            return (folder / ref).read_text().strip()
    packed = common / "packed-refs"
    if packed.is_file():
        for row in packed.read_text().splitlines():
            if row.endswith(" " + ref):
                return row.split(" ", 1)[0]
    return ""  # no commit yet
