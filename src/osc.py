import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import NoReturn

from databases import (
    clone_db,
    db_name,
    drop_db,
    install_prefix,
    install_snapshot,
    list_dbs,
    seed_data,
)
from player import play_in_browser, save_mp4
from scenarios import RunLog, load_scenario, write_index
from server import ensure_port_free, odoo_server, odoo_version
from session import command as session_command, serve
from helpers import REPO, say


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run", "drop", "index", "session"])
    parser.add_argument("slug", nargs="?", help="the scenario; for session: start, do, play, look, steps, reset, stop")
    parser.add_argument("arg", nargs="?", help="session only: the slug (start), steps JSON (do), N or N-M (play)")
    parser.add_argument("--dry", action="store_true")
    parser.add_argument("--stop-after", type=int, metavar="N")
    args = parser.parse_args()
    if args.command == "session":       # ./osc session <action> [arg]: see src/session.py
        if not args.slug:
            parser.error("session needs an action: start, do, play, look, steps, reset or stop")
        if args.slug == "_serve":
            # the background process started by ./osc session start
            serve(args.arg)
        else:
            session_command(args.slug, args.arg)
        return
    if args.command != "index" and not args.slug:
        parser.error(f"{args.command} needs a slug")
    if args.stop_after is not None and args.stop_after < 1:
        parser.error("--stop-after N needs N >= 1")

    try:
        if args.command == "run":
            run(args.slug, args.dry, args.stop_after)
        elif args.command == "drop":
            drop_scenario_dbs(args.slug)
    finally:        # also after a failed run, so new drafts show up too
        write_index()


def run(slug: str, dry: bool, stop_after: int | None = None) -> NoReturn:
    sc, folder = load_scenario(slug, dry)
    ensure_port_free()
    version, db, started = odoo_version(), db_name(slug), datetime.now()
    # Technical leftovers (server log, raw video, failure screenshot, dry-run log) stay out of scenarios/.
    tmp = Path(tempfile.mkdtemp(prefix=f"osc_{slug}_"))

    # The install snapshot is keyed by the modules and the Odoo code, so it equals a fresh install.
    clone_db(install_snapshot(sc), db)
    seed_data(db, folder)
    with odoo_server(db, tmp / "odoo.log"):
        steps, raw_video = play_in_browser(sc, db, tmp, record=not dry, stop_after=stop_after, quick=dry)

    expected = min(stop_after or len(sc["steps"]), len(sc["steps"]))
    passed = len(steps) == expected and all(step["ok"] for step in steps)
    out = tmp if dry else folder / "runs" / f"{version}_{started:%Y%m%d-%H%M}"
    out.mkdir(parents=True, exist_ok=True)
    log: RunLog = {
        "scenario": slug, "odoo_version": version, "date": started.isoformat(timespec="seconds"),
        "mode": sc["mode"], "dry": dry, "ok": passed, "stopped_after": stop_after,
        "total_steps": len(sc["steps"]), "steps": steps,
    }
    (out / "run.json").write_text(json.dumps(log, indent=2))
    if raw_video:
        save_mp4(raw_video, out / "video.mp4", title=sc.get("title", slug),
                 comment=f"Odoo {version} | {started:%Y-%m-%d %H:%M} | {slug}")
        say(f"Video: {out / 'video.mp4'}")

    if not passed:
        result = "FAILED"
    elif expected < len(sc["steps"]):
        result = f"steps 1-{expected} passed, stopped there"
    else:
        result = "all steps passed"
    say(f"Run log: {out / 'run.json'}  ({result})")
    if not passed:
        say(f"Failure: {tmp / 'failure.png'}  {tmp / 'failure.html'}   Server log: {tmp / 'odoo.log'}")
    elif stop_after:
        say(f"Page after step {expected}: {tmp / 'stop.png'}  {tmp / 'stop.html'}")
    sys.exit(0 if passed else 1)


def drop_scenario_dbs(slug: str) -> None:
    """The run database and the install snapshot of the scenario's modules (shared with the scenarios that
    have the same modules: they rebuild it on their next run)."""
    db = db_name(slug)
    file = REPO / "scenarios" / slug / "scenario.json"
    prefix = install_prefix(json.loads(file.read_text())) if file.is_file() else None
    for name in list_dbs():
        if name == db or (prefix and name.startswith(prefix)):
            drop_db(name)


if __name__ == "__main__":
    main()
