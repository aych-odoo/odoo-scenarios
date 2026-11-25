"""Shared by init.py, switch_version.py, and src/osc.py (for read_config).

Standard library only, Python 3.10+ (Ubuntu 22.04's python3).
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent     # the project folder (parent of scripts/)
# Odoo's own install guide: users install Odoo (sources, Python dependencies, PostgreSQL) with it.
ODOO_GUIDE = "https://www.odoo.com/documentation/20.0/administration/on_premise/source.html"


# ===== Printing ================================================================================

# Colors only when printing to a terminal.
if sys.stdout.isatty():
    BOLD, GREEN, YELLOW, RED, RESET = "\033[1m", "\033[32m", "\033[33m", "\033[31m", "\033[0m"
else:
    BOLD = GREEN = YELLOW = RED = RESET = ""

sys.stdout.reconfigure(line_buffering=True)       # print in order with git/pip output, even when piped


def say(text=""):
    """Print one line to the terminal."""
    sys.stdout.write(f"{text}\n")


def step(text):
    say(f"\n{BOLD}==> {text}{RESET}")


def ok(text):
    say(f"  {GREEN}✓{RESET} {text}")


def warn(text):
    say(f"  {YELLOW}!{RESET} {text}")


def die(text):
    sys.exit(f"\n  {RED}✗ {text}{RESET}")


# ===== Commands ================================================================================

def run(command, quiet=False):
    """Run a command, e.g. run(["git", "pull"]). Returns True if it succeeded.
    Its output shows in the terminal, unless quiet=True. A program that doesn't exist counts as failed."""
    hide = subprocess.DEVNULL if quiet else None
    try:
        subprocess.run([str(part) for part in command], stdout=hide, stderr=hide, check=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def output(command):
    """Run a command and return what it printed ("" if it failed)."""
    try:
        result = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return ""
    return result.stdout.strip()


def branch_of(repo):
    """e.g. "20.0" """
    return output(["git", "-C", repo, "branch", "--show-current"])


# ===== config.toml =============================================================================

def read_config(path):
    """config.toml → {"community": "/home/me/odoo/community", "port": "8079", ...} ({} if no file).

    Our config is simple, one `key = value` per line, so no TOML library is needed
    (tomllib only exists from Python 3.11; Ubuntu 22.04 has 3.10). Lines starting with # are skipped.
    """
    config = {}
    if path.exists():
        for line in path.read_text().splitlines():
            key, equals, value = line.partition("=")       # 'port = 8079' → 'port ', '=', ' 8079'
            if equals and not key.strip().startswith("#"):
                config[key.strip()] = value.strip().strip('"')
    return config


def load_config():
    """The project's config.toml, which must exist and name community, enterprise and python."""
    config = read_config(REPO / "config.toml")
    missing = [key for key in ("community", "enterprise", "python") if not config.get(key)]
    if missing:
        die(f"{REPO}/config.toml is missing or incomplete ({', '.join(missing)}): run {REPO}/scripts/init.py first.")
    return config
