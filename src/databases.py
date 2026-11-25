import hashlib
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

from helpers import say
from scenarios import Scenario
from server import odoo_bin, odoo_shell
from settings import CONFIG, FILESTORE, QUIET_UI


def db_name(slug: str) -> str:
    slug = slug.replace("-", "_")
    if len(slug) > 59:
        slug = f"{slug[:50]}_{short_hash(slug)}"
    return f"osc_{slug}"


def list_dbs() -> list[str]:
    # stdout only: if psql fails (Postgres down, no role), its error shows in the terminal and the run stops
    out = subprocess.run(["psql", "-lqt"], stdout=subprocess.PIPE, text=True, check=True).stdout
    return [line.split("|")[0].strip() for line in out.splitlines()]


def drop_db(db: str) -> None:
    subprocess.run(["dropdb", "--if-exists", db], check=True)
    shutil.rmtree(FILESTORE / db, ignore_errors=True)


def clone_db(src: str, dst: str) -> None:
    drop_db(dst)
    subprocess.run(["createdb", "-T", src, dst], check=True)
    if (FILESTORE / src).exists():
        shutil.copytree(FILESTORE / src, FILESTORE / dst)


def rename_db(src: str, dst: str) -> None:
    drop_db(dst)
    subprocess.run(
        ["psql", "-q", "-d", "template1", "-c", f'ALTER DATABASE "{src}" RENAME TO "{dst}"'],
        check=True,
    )
    if (FILESTORE / src).exists():
        (FILESTORE / src).rename(FILESTORE / dst)


def install_modules(db: str, modules: list[str]) -> None:
    drop_db(db)
    say(f"Installing {modules} in {db} ...")
    subprocess.run(odoo_bin(db, "-i", ",".join(modules), "--stop-after-init"), check=True)


def seed_data(db: str, folder: Path) -> None:
    say("Seeding data (setup.py) ...")
    odoo_shell(db, setup_code(folder) + QUIET_UI)


def short_hash(*parts: str | bytes) -> str:
    return hashlib.sha1(b"".join(p if isinstance(p, bytes) else p.encode() for p in parts)).hexdigest()[:8]


def install_prefix(sc: Scenario) -> str:
    """Name prefix of the install snapshots of the scenario's modules (any Odoo code, any week)."""
    return f"osc_install_{short_hash(json.dumps(sorted(sc['modules'])))}_"


def install_snapshot(sc: Scenario) -> str:
    """Return the name of a database with the scenario's modules installed and nothing else, building it
    first if it doesn't exist yet. Every run copies it instead of installing the modules itself:

        clone_db(install_snapshot(sc), "osc_<slug>")    # seconds, instead of minutes for the install
        seed_data("osc_<slug>", folder)                 # then setup.py adds the scenario's data

    Why: installing modules is the slow part of a run (minutes), and its result only depends on which
    modules and which Odoo code. So it is done once and reused, like a cache.

    The name is the cache key:  osc_install_<modules hash>_<code hash>
      <modules hash>  the sorted module list: scenarios with the same modules share the snapshot.
      <code hash>     commit + uncommitted changes + untracked files of community and enterprise, plus the
                      current week. After a pull, a branch switch or a local edit the name changes, so a
                      new snapshot gets built: a snapshot never holds older code than the run uses. The
                      week makes it rebuild weekly, long before the expiry date Odoo sets on the database
                      at install.

    Building one:
      1. drop the older snapshots of the same modules (same prefix, other code hash): no longer used.
      2. install into <name>_building, then rename it to <name>. If the install fails or is interrupted,
         only <name>_building is left over; the next run starts again rather than use a broken snapshot.

    ./osc drop <slug> drops the snapshots of the scenario's modules too, to force a rebuild."""
    prefix = install_prefix(sc)
    name = prefix + short_hash(odoo_code_state(), f"{date.today():%G-%V}")
    existing = list_dbs()
    if name not in existing:
        for old in existing:
            if old.startswith(prefix):      # older code or week, and the leftover of an interrupted build
                drop_db(old)
        install_modules(f"{name}_building", sc["modules"])
        rename_db(f"{name}_building", name)
    return name


def setup_code(folder: Path) -> str:
    setup = folder / "setup.py"
    return setup.read_text() if setup.exists() else ""


def odoo_code_state() -> bytes:
    """Current commit + uncommitted changes + untracked files of both repos: any pull, checkout, local edit
    or new module changes it."""
    state = b""
    for repo in (CONFIG["community"], CONFIG["enterprise"]):
        for git_command in (["rev-parse", "HEAD"], ["diff", "HEAD"], ["ls-files", "--others", "--exclude-standard"]):
            state += subprocess.run(["git", "-C", repo, *git_command], capture_output=True, check=True).stdout
    return state
