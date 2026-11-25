#!/usr/bin/env python3
"""odoo-scenarios setup (Ubuntu). Run it with:

    python3 -c "$(curl -fsSL https://raw.githubusercontent.com/aych-odoo/odoo-scenarios/master/scripts/init.py)"

or, once downloaded:  ~/odoo-scenarios/scripts/init.py
Safe to re-run: it updates the project and only redoes what is missing.

Standard library only, Python 3.10+: it runs with Ubuntu's own python3 (22.04 or newer).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Literal, NoReturn

REPO_URL = "https://github.com/aych-odoo/odoo-scenarios.git"
DEFAULT_DIR = Path.home() / "odoo-scenarios"


# ===== 0. Started with curl: download the project, then run its own copy of this script =======

def bootstrap() -> NoReturn:
    """With python3 -c "$(curl ...)" there is no file on disk, so src/helpers.py can't be imported.
    Download (or update) the project into ~/odoo-scenarios, then run its scripts/init.py instead."""
    if not shutil.which("git"):
        sys.exit("git is missing. Install it (Ubuntu: sudo apt install -y git) and run this again.")

    if not DEFAULT_DIR.exists():
        try:
            subprocess.run(["git", "clone", REPO_URL, str(DEFAULT_DIR)], check=True)
        except subprocess.CalledProcessError:
            sys.exit("Could not download odoo-scenarios. Check your internet connection and run this again.")
    else:
        try:
            subprocess.run(["git", "-C", str(DEFAULT_DIR), "pull", "--ff-only"], check=True)
        except subprocess.CalledProcessError:
            sys.exit(f"! Could not update {DEFAULT_DIR} (local changes?)")

    script = DEFAULT_DIR / "scripts/init.py"
    if not script.is_file():
        sys.exit(f"{script} not found: {DEFAULT_DIR} is an old copy. Update it with:  git -C {DEFAULT_DIR} pull")
    os.environ["OSC_INIT_RESTARTED"] = "1"      # already updated: the on-disk run skips git pull
    os.execv(sys.executable, [sys.executable, str(script)])     # replaces this run, never returns


if "__file__" not in globals():
    bootstrap()

# From here on this file runs from disk, next to src/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))   # to import helpers.py
from helpers import (  # noqa: E402
    ODOO_GUIDE,
    REPO,
    branch_of,
    die,
    ok,
    output,
    read_config,
    run,
    say,
    step,
    warn,
)

HOME = Path.home()
DEFAULT_PORT = "8070"

OdooKind = Literal["community", "enterprise"]

# Where to look for existing Odoo folders (the one from config.toml is tried first).
PLACES_TO_LOOK: dict[OdooKind, list[Path]] = {
    "community": [HOME / "odoo/community", HOME / "odoo/odoo", HOME / "src/odoo", HOME / "odoo", HOME / "community"],
    "enterprise": [HOME / "odoo/enterprise", HOME / "src/enterprise", HOME / "enterprise"],
}

# Succeeds for Ubuntu's own python3 (23.04+): apt manages it, so pip refuses to install into it
# (PEP 668). A venv made from it is not managed.
IS_APT_MANAGED = (
    "import os, sys, sysconfig; sys.exit(not (sys.prefix == sys.base_prefix and "
    "os.path.isfile(os.path.join(sysconfig.get_path('stdlib'), 'EXTERNALLY-MANAGED'))))"
)
# Succeeds only if Playwright imports and its Chromium starts.
PLAYWRIGHT_CHECK = """
from playwright.sync_api import sync_playwright
with sync_playwright() as playwright:
    playwright.chromium.launch().close()
"""


# ===== Main flow ===============================================================================

def main() -> None:
    if not sys.stdin.isatty():
        die("This setup asks questions: run it in a terminal.")
    if not shutil.which("git"):
        die("git is missing. Install it (Ubuntu: sudo apt install -y git) and run this again.")

    update_repo()
    config = read_config(REPO / "config.toml")
    community, enterprise = choose_odoo_folders(config)
    python = choose_python(config)
    install_system_packages(python)
    write_config(config, community, enterprise, python)
    install_playwright(python)
    print_summary(community, enterprise, python)


# ===== 1. Project ==============================================================================

def update_repo() -> None:
    step("odoo-scenarios project")
    if os.environ.get("OSC_INIT_RESTARTED"):     # updated just before this run
        ok(f"Up to date: {REPO}")
        return

    # If the update changed anything, restart with the new version of this script.
    commit_before = output(["git", "-C", REPO, "rev-parse", "HEAD"])
    if not run(["git", "-C", REPO, "pull", "--ff-only", "-q"]):
        warn(f"Could not update {REPO} (local changes?). Continuing with the current version.")
        return
    ok(f"Up to date: {REPO}")
    if output(["git", "-C", REPO, "rev-parse", "HEAD"]) != commit_before:
        os.environ["OSC_INIT_RESTARTED"] = "1"
        os.execv(sys.executable, [sys.executable, str(REPO / "scripts/init.py")])   # never returns


# ===== 2. Odoo source folders ==================================================================

def choose_odoo_folders(config: dict[str, str]) -> tuple[Path, Path]:
    community = choose_odoo_folder("community", config)
    enterprise = choose_odoo_folder("enterprise", config)

    community_branch, enterprise_branch = branch_of(community), branch_of(enterprise)
    if community_branch != enterprise_branch:
        warn(f"community is on '{community_branch}' but enterprise is on '{enterprise_branch}'. They must match. Fix it with:")
        warn(f"    {REPO}/scripts/switch_version.py {community_branch or '<version>'}")
    return community, enterprise


def choose_odoo_folder(kind: OdooKind, config: dict[str, str]) -> Path:
    """Offer the first valid folder found; otherwise ask for its path. Returns the folder."""
    places = [Path(config[kind])] if config.get(kind) else []
    places += PLACES_TO_LOOK[kind]

    found = next((place for place in places if is_odoo_folder(kind, place)), None)
    if found and ask_yes_no(f"Found {kind} at {found} (branch: {branch_of(found)}). Use it?"):
        ok(f"{kind}: {found}")
        return found

    while True:
        path = Path(ask(f"Path to your {kind} folder")).expanduser().resolve()   # ~/x/../y → /home/me/y
        if is_odoo_folder(kind, path):
            ok(f"{kind}: {path}")
            return path
        warn(f"'{path}' is not an Odoo {kind} folder.")


def is_odoo_folder(kind: OdooKind, path: Path) -> bool:
    if kind == "community":
        return (path / "odoo-bin").is_file() and (path / "odoo/release.py").is_file()
    return (path / "web_enterprise/__manifest__.py").is_file()


# ===== 3. Python ===============================================================================

def choose_python(config: dict[str, str]) -> Path:
    """The Python that runs Odoo: python3 if the user followed the guide, or their own (e.g. a venv)."""
    step("Python")
    say("  The Python that runs your Odoo: python3 if you followed the guide as is, or your own")
    say("  (e.g. a venv's bin/python). Playwright gets installed into it.")
    default = config.get("python") or shutil.which("python3") or ""
    while True:
        reply = ask("Python", default)
        # A bare name like python3 is looked up on PATH. abspath, not resolve(): resolving a venv's
        # bin/python would lead to the system Python.
        python = Path(os.path.abspath(Path(shutil.which(reply) or reply).expanduser()))
        version = output([python, "--version"])
        if version:
            ok(f"Python: {python} ({version})")
            return python
        warn(f"{python} does not run.")


# ===== 4. System packages ======================================================================

def install_system_packages(python: Path) -> None:
    step("System packages")

    missing: list[str] = []
    if not shutil.which("ffmpeg"):
        missing.append("ffmpeg")        # encodes the videos
    if not has_pip(python):
        missing.append("python3-pip")   # installs Playwright
    if not missing:
        ok("All installed")
        return
    if not shutil.which("apt-get"):
        die(f"Not Ubuntu/Debian: install {' and '.join(missing)} yourself, then run this again.")

    say(f"  Installing: {' '.join(missing)}")
    say("  (it asks for your computer password; nothing shows while you type it)")
    if not (run(["sudo", "apt-get", "update", "-q"]) and run(["sudo", "apt-get", "install", "-y", *missing])):
        die("Installing system packages failed (see above). Fix it and run this again.")
    if not has_pip(python):     # python3-pip only serves Ubuntu's own python3
        die(f"{python} has no pip. Add it with:  {python} -m ensurepip --user   then run this again.")
    ok("Installed")


def has_pip(python: Path) -> bool:
    return run([python, "-m", "pip", "--version"], quiet=True)


# ===== 5. config.toml ==========================================================================

def write_config(config: dict[str, str], community: Path, enterprise: Path, python: Path) -> None:
    step("Settings (config.toml)")

    port = config.get("port", DEFAULT_PORT)     # keep the user's own port if they had set one
    (REPO / "config.toml").write_text(f"""\
# Written by scripts/init.py (re-running it keeps port). See config.example.toml.
community = "{community}"
enterprise = "{enterprise}"
# Python that runs odoo-bin and src/osc.py (re-run scripts/init.py to change it: it installs Playwright there).
python = "{python}"
# HTTP port for the scenario server.
port = {port}
""")
    ok(f"{REPO}/config.toml (port {port})")


# ===== 6. Playwright ===========================================================================

def install_playwright(python: Path) -> None:
    step(f"Playwright + Chromium ({python})")
    if run([python, "-c", PLAYWRIGHT_CHECK], quiet=True):
        ok("Ready (Chromium starts)")
        return

    say(f"  Installing Playwright from {REPO}/requirements.txt ...")
    pip_install: list[str | Path] = [python, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    if run([python, "-c", IS_APT_MANAGED], quiet=True):
        # Install for this user only (~/.local): the apt-installed packages stay untouched.
        pip_install += ["--user", "--break-system-packages"]
    if not run([*pip_install, "-r", REPO / "requirements.txt"]):
        die("Installing Playwright failed (see above). Fix it and run this again.")

    say("  Installing Chromium (it may ask for your password, for the system libraries Chromium needs) ...")
    with_deps = ["--with-deps"] if shutil.which("apt-get") else []
    if not run([python, "-m", "playwright", "install", *with_deps, "chromium"]):
        die("Installing Chromium failed (see above). Fix it and run this again.")

    if not run([python, "-c", PLAYWRIGHT_CHECK]):
        die("Playwright is installed but Chromium does not start (see above). Fix it and run this again.")
    ok("Ready (Chromium starts)")


# ===== 7. Summary ==============================================================================

def print_summary(community: Path, enterprise: Path, python: Path) -> None:
    step("Done")
    ok(f"Project:    {REPO}")
    ok(f"Community:  {community} ({branch_of(community)})")
    ok(f"Enterprise: {enterprise} ({branch_of(enterprise)})")
    ok(f"Python:     {python} ({output([python, '--version'])})")

    if shutil.which("psql"):
        ok("PostgreSQL client found")
    else:
        warn(f"PostgreSQL not found: see the PostgreSQL part of {ODOO_GUIDE}")
    if shutil.which("claude"):
        ok("Claude Code found")
    else:
        warn("Claude Code not found on PATH (fine if your sandboxed Claude command provides it).")

    # HELP.md is written for the default ~/odoo-scenarios: show this copy's real path instead.
    shown = f"~/{REPO.relative_to(HOME)}" if REPO.is_relative_to(HOME) else str(REPO)
    say()
    for line in (REPO / "HELP.md").read_text().replace("~/odoo-scenarios", shown).splitlines():
        say("    " + line)


# ===== Questions ===============================================================================

def ask(question: str, default: str = "") -> str:
    """Ask a question. Returns what the user typed, or the default if they just press Enter."""
    prompt = f"  {question} [{default}]: " if default else f"  {question}: "
    try:
        reply = input(prompt).strip()
    except EOFError:                # input closed (Ctrl+D)
        say()
        sys.exit(1)
    return reply or default


def ask_yes_no(question: str) -> bool:
    """Enter or anything else = yes, an answer starting with n/N = no."""
    return not ask(f"{question} [Y/n]").lower().startswith("n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:       # Ctrl+C
        say()
        sys.exit(130)
