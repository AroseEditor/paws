from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import git, state
from .checkout import find_checkout
from .install import reinstall
from .repo import repo_branch, repo_url


@dataclass
class Status:
    state: str
    message: str
    local: str | None = None
    remote: str | None = None
    behind: int = 0
    subjects: list[str] = field(default_factory=list)
    checkout: Path | None = None

    @property
    def can_apply(self) -> bool:
        return self.state == "behind"


def check(url: str | None = None, branch: str | None = None, checkout: Path | None = None) -> Status:
    url, branch = url or repo_url(), branch or repo_branch()
    checkout = checkout or find_checkout()
    if checkout is None:
        return Status("unmanaged", "not a git checkout, so it can't update itself (use your package manager)")
    try:
        local = git.head(checkout)
    except git.GitError as error:
        return Status("error", f"couldn't read the local build: {error}", checkout=checkout)
    try:
        remote = git.fetch(checkout, url, branch)
    except git.GitError as error:
        return Status("offline", f"couldn't reach the repo ({error})", local=local, checkout=checkout)
    try:
        behind = git.count_behind(checkout, remote)
        if behind == 0:
            return Status("current", "up to date", local=local, remote=remote, checkout=checkout)
        subs = git.subjects(checkout, remote)
        if not git.can_fast_forward(checkout, remote):
            return Status(
                "blocked",
                f"{behind} new, but this checkout has commits of its own",
                local,
                remote,
                behind,
                subs,
                checkout,
            )
        # local edits are not a reason to hold on their own: git fast-forwards fine when the incoming
        # commits don't touch them, and refuses (no data lost) when they do. apply() reports that.
    except git.GitError as error:
        return Status(
            "error", f"couldn't compare with the repo: {error}", local=local, remote=remote, checkout=checkout
        )
    return Status("behind", f"{behind} new commit{'s' if behind != 1 else ''}", local, remote, behind, subs, checkout)


def apply(status: Status, installer: Callable[[Path], tuple[bool, str]] = reinstall) -> Status:
    if not status.can_apply or status.checkout is None or status.remote is None:
        return status
    co = status.checkout
    try:
        git.fast_forward(co, status.remote)
    except git.GitError as error:
        if git.is_dirty(co):
            files = git.changed_files(co)
            shown = ", ".join(files[:3]) + ("..." if len(files) > 3 else "")
            return Status(
                "blocked",
                f"update held: git won't overwrite local changes ({shown or 'dirty checkout'}). "
                "`paws update --force` stashes them and updates",
                status.local,
                status.remote,
                status.behind,
                status.subjects,
                co,
            )
        return Status("error", f"pull failed: {error}", status.local, status.remote, status.behind, status.subjects, co)
    ok, why = installer(co)
    if not ok:
        try:
            git._run(["reset", "--hard", "--quiet", status.local], co, timeout=30.0)
        except git.GitError:
            pass
        return Status(
            "error",
            f"install failed, rolled back ({why})",
            status.local,
            status.remote,
            status.behind,
            status.subjects,
            co,
        )
    state.save(installed=status.remote)
    return Status(
        "updated",
        f"updated to {git.short(status.remote)}",
        status.local,
        status.remote,
        status.behind,
        status.subjects,
        co,
    )


def record(status: Status):
    state.save(checked_at=time.time(), state=status.state, remote=status.remote, local=status.local)


def force(url: str | None = None, branch: str | None = None, keep_changes: bool = True) -> Status:
    """get onto the remote tip whatever git thinks of the checkout.

    plain update stops at "blocked" - local edits, or commits that aren't ours - because a
    fast-forward would fail or silently drop work. --force is the deliberate override: local
    changes get stashed by default so they can be recovered by hand, then the checkout is reset
    onto the remote tip and reinstalled.

    an unmanaged install (not a git checkout, e.g. a plain `pip install paws`) still can't be
    force-updated: there's nothing to reset. that reports honestly instead of claiming success.
    """
    url, branch = url or repo_url(), branch or repo_branch()
    checkout = find_checkout()
    if checkout is None:
        return Status("unmanaged", "not a git checkout, so --force has nothing to work on (use your package manager)")

    try:
        local = git.head(checkout)
    except git.GitError as error:
        return Status("error", f"couldn't read the local build: {error}", checkout=checkout)
    try:
        remote = git.fetch(checkout, url, branch)
    except git.GitError as error:
        return Status("offline", f"couldn't reach the repo ({error})", local=local, checkout=checkout)

    try:
        subs = git.subjects(checkout, remote)
        behind = git.count_behind(checkout, remote)
        dirty = git.is_dirty(checkout)
    except git.GitError as error:
        return Status(
            "error", f"couldn't compare with the repo: {error}", local=local, remote=remote, checkout=checkout
        )

    stashed = ""
    if keep_changes and (dirty or not git.can_fast_forward(checkout, remote)):
        ref = git.stash(checkout)
        if ref:
            stashed = f" local changes were stashed ({ref})"

    try:
        git.hard_reset(checkout, remote)
    except git.GitError as error:
        return Status("error", f"forced update failed: {error}", local, remote, behind, subs, checkout)

    ok, why = reinstall(checkout)
    if not ok:
        try:
            git.hard_reset(checkout, local)
        except git.GitError:
            pass
        return Status(
            "error",
            f"install failed, rolled back to {git.short(local)} ({why})",
            local,
            remote,
            behind,
            subs,
            checkout,
        )
    state.save(installed=remote)
    note = stashed or (" nothing was changed locally" if not dirty else "")
    return Status(
        "updated",
        f"forced to {git.short(remote)}{note}",
        local,
        remote,
        behind,
        subs,
        checkout,
    )
