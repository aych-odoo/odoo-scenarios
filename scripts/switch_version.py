#!/usr/bin/env python3
"""Switch Odoo community and enterprise to the same version.

    scripts/switch_version.py 20.0
    scripts/switch_version.py saas-19.3     (or just 19.3)
    scripts/switch_version.py master
    scripts/switch_version.py               show the current versions

It does not touch the Python packages. If the new version needs different ones, install them
as in Odoo's guide (ODOO_GUIDE in src/helpers.py); Claude tells you when.

Standard library only, Python 3.10+ (runs with Ubuntu's own python3, 22.04 or newer).
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))   # to import helpers.py
from helpers import ODOO_GUIDE, REPO, Command, branch_of, die, load_config, ok, output, run, say  # noqa: E402


def main() -> None:
    config = load_config()
    community, enterprise = Path(config["community"]), Path(config["enterprise"])

    if len(sys.argv) < 2:
        show_current_versions(community, enterprise)
        return

    version = normalize_version(sys.argv[1])

    # Check both repositories before changing anything, so they never end up on different versions.
    for repo in (community, enterprise):
        check_no_local_changes(repo)
    for repo in (community, enterprise):
        fetch_version(repo, version)

    for repo in (community, enterprise):
        switch_to(repo, version)

    say(f"Done: community and enterprise are on {version}.")
    say("If Odoo then reports missing Python packages, install them for this version as in the")
    say(f"Dependencies part of {ODOO_GUIDE}")


def show_current_versions(community: Path, enterprise: Path) -> None:
    say(f"community  ({community}): {branch_of(community)}")
    say(f"enterprise ({enterprise}): {branch_of(enterprise)}")
    say()
    say(f"Switch with: {sys.argv[0]} <version>    e.g. 20.0, saas-19.3 (or 19.3), master")


def normalize_version(version: str) -> str:
    """19.3 → saas-19.3 (anything else is returned unchanged).

    Regex:  \\d+\\.[1-9]\\d*      (fullmatch = the whole text must match)
      \\d+     one or more digits        19
      \\.      a dot                     .
      [1-9]   a digit that is not 0     3
      \\d*     maybe more digits
    Matches 19.3, 18.4, 17.12.   Does not match 19.0, saas-19.3, master.
    """
    if re.fullmatch(r"\d+\.[1-9]\d*", version):
        return f"saas-{version}"
    return version


def check_no_local_changes(repo: Path) -> None:
    if not (repo / ".git").is_dir():
        die(f"{repo} is not a git folder. Check config.toml (or run {REPO}/scripts/init.py).")
    # --porcelain prints one line per changed file; no output = nothing changed.
    if output(["git", "-C", repo, "status", "--porcelain", "--untracked-files=no"]):
        die(f"{repo} has local changes, so it can't switch. Put them aside with:  git -C {repo} stash   then try again.")


def fetch_version(repo: Path, version: str) -> None:
    """Download that version's branch, e.g. origin's 20.0 into origin/20.0.
    (Written out in full so it also works on clones that only track one branch.)"""
    say(f"Fetching {version} in {repo} ...")
    if not run(["git", "-C", repo, "fetch", "-q", "origin", f"+refs/heads/{version}:refs/remotes/origin/{version}"]):
        die(f"Could not get version '{version}' for {repo}. "
            "Check the name (e.g. 20.0, saas-19.3, master) and your GitHub login.")


def switch_to(repo: Path, version: str) -> None:
    git: Command = ["git", "-C", repo]
    if run([*git, "show-ref", "-q", "--verify", f"refs/heads/{version}"]):
        # The branch exists locally: switch to it and bring it up to date.
        switched = run([*git, "switch", "-q", version]) and run([*git, "merge", "-q", "--ff-only", f"origin/{version}"])
    else:
        # First time on this version: create the local branch from the downloaded one.
        switched = run([*git, "switch", "-q", "-c", version, "--track", f"origin/{version}"])
    if not switched:
        die(f"Could not switch {repo} to {version} (see above).")
    ok(f"{repo} → {version}")


if __name__ == "__main__":
    main()
