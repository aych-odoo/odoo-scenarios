"""Record an Odoo business scenario as a captioned video.

    ./osc run  <slug> [--dry]   build a fresh DB, seed it, play the flow, record
    ./osc drop <slug>           drop the scenario databases (incl. the dry-run seed snapshot)
    ./osc index                 rewrite scenarios/INDEX.md (also done after every run and drop)

--dry    verify the flow at full speed without recording (works on drafts); writes nothing into the
         scenario folder. Starts from a copy of a seeded snapshot, rebuilt when modules, setup.py or Odoo code change.

A run: build the database → start Odoo on it → log in off camera → play the steps in Chromium
(recorded unless --dry) → write run.json and video.mp4.
"""
import argparse
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))   # to import helpers.py
from helpers import REPO, load_config  # noqa: E402

try:
    from playwright.sync_api import Browser, Page, sync_playwright
except ModuleNotFoundError:
    sys.exit(f"Playwright is not installed in {sys.executable} (python in {REPO}/config.toml).\n"
             f"Run {REPO}/scripts/init.py: it installs it, or lets you choose another Python.")


# ===== scenario.json ===========================================================================

class Step(TypedDict, total=False):
    """One entry of "steps"."""
    caption: str                # what the viewer reads
    action: Literal["goto", "click", "fill", "select", "press", "login", "wait", "server", "pause"]
    target: str                 # selector, or URL path for "goto"
    value: str | int | float    # text, key, login, seconds or Python code, depending on the action
    pause: float                # seconds to hold after the step (default: the mode's pace)


class Scenario(TypedDict, total=False):
    """scenarios/<slug>/scenario.json. The odoo-scenario skill explains how to write one."""
    title: str
    request: str                # the user's words, verbatim
    mode: Literal["demo", "test"]
    status: Literal["draft", "approved"]    # only approved scenarios get recorded
    created: str                # "YYYY-MM-DD HH:MM", set once
    modules: list[str]          # installed on the fresh database
    start_as: str               # login used off camera before recording (default "admin")
    users: dict[str, dict]      # {login: {"password": ..., "role": ...}}
    steps: list[Step]


# ===== Settings ================================================================================

CONFIG = load_config()                      # config.toml; all values are strings
PORT = CONFIG.get("port", "8070")
URL = f"http://localhost:{PORT}"
# Odoo's data_dir for our databases only (passed as --data-dir): attachments, sessions, downloaded apps.
# Your own Odoo's ~/.local/share/Odoo stays untouched, and deleting this folder removes it all.
DATA_DIR = REPO / ".odoo-data"
FILESTORE = DATA_DIR / "filestore"         # attachments of database X: FILESTORE / X
SCREEN = {"width": 1920, "height": 1080}
OVERLAY_JS = (Path(__file__).resolve().parent / "overlay.js").read_text()   # fake cursor + captions

PACE = {
    # slow_mo: ms added to every browser action    type_delay: ms between typed keys (0 = paste at once)
    # pause: seconds to hold after each step       mouse_steps: how smoothly the cursor glides
    "demo": {"slow_mo": 150, "type_delay": 70, "pause": 1.5, "mouse_steps": 25},
    "test": {"slow_mo": 0, "type_delay": 0, "pause": 0.4, "mouse_steps": 1},
}

# Run after setup.py on every database, so nothing pops up uninvited in the video.
QUIET_UI = """
users = env['res.users'].with_context(active_test=False).search([])
if 'tour_enabled' in users._fields:
    users.write({'tour_enabled': False})
if 'odoobot_state' in users._fields:
    users.write({'odoobot_state': 'disabled'})
"""


# ===== Commands ================================================================================

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run", "drop", "index"])
    parser.add_argument("slug", nargs="?")
    parser.add_argument("--dry", action="store_true")
    args = parser.parse_args()
    if args.command != "index" and not args.slug:
        parser.error(f"{args.command} needs a slug")

    try:
        if args.command == "run":
            run(args.slug, args.dry)
        elif args.command == "drop":
            drop_scenario_dbs(args.slug)
    finally:        # also after a failed run, so new drafts show up too
        write_index()


def run(slug: str, dry: bool):
    sc, folder = load_scenario(slug, dry)
    ensure_port_free()
    version, db, started = odoo_version(), db_name(slug), datetime.now()
    # Technical leftovers (server log, raw video, failure screenshot, dry-run log) stay out of scenarios/.
    tmp = Path(tempfile.mkdtemp(prefix=f"osc_{slug}_"))

    if dry:
        clone_db(seed_snapshot(db, sc, folder), db)     # seconds instead of a full install
    else:
        build_db(db, sc, folder)                        # recordings always start from a fresh install
    with odoo_server(db, tmp / "odoo.log"):
        steps, raw_video = play_in_browser(sc, db, tmp, record=not dry)

    passed = len(steps) == len(sc["steps"]) and all(step["ok"] for step in steps)
    out = tmp if dry else folder / "runs" / f"{version}_{started:%Y%m%d-%H%M}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "run.json").write_text(json.dumps({
        "scenario": slug, "odoo_version": version, "date": started.isoformat(timespec="seconds"),
        "mode": sc["mode"], "dry": dry, "ok": passed, "steps": steps,
    }, indent=2))
    if raw_video:
        save_mp4(raw_video, out / "video.mp4", title=sc.get("title", slug),
                 comment=f"Odoo {version} | {started:%Y-%m-%d %H:%M} | {slug}")
        print(f"Video: {out / 'video.mp4'}")

    print(f"Run log: {out / 'run.json'}  ({'all steps passed' if passed else 'FAILED'})")
    if not passed:
        print(f"Failure screenshot: {tmp / 'failure.png'}   Server log: {tmp / 'odoo.log'}")
    sys.exit(0 if passed else 1)


def load_scenario(slug: str, dry: bool) -> tuple[Scenario, Path]:
    folder = REPO / "scenarios" / slug
    if not (folder / "scenario.json").is_file():
        sys.exit(f"No scenario '{slug}': {folder}/scenario.json not found.")
    sc: Scenario = json.loads((folder / "scenario.json").read_text())
    sc.setdefault("mode", "demo")

    if dry:     # only verifies the steps: full speed, no time to read the captions
        sc["mode"] = "test"
        for step in sc["steps"]:
            step["pause"] = 0
    elif sc.get("status") != "approved":
        sys.exit(f"Scenario '{slug}' is not approved (status: {sc.get('status')}). Approve steps.md first.")
    return sc, folder


def drop_scenario_dbs(slug):
    db = db_name(slug)
    for name in list_dbs():
        if name == db or name.startswith(f"{db}_seed_"):
            drop_db(name)


def write_index():
    """scenarios/INDEX.md: every scenario, newest first, so people can find one without knowing its slug."""
    rows = []
    for file in (REPO / "scenarios").glob("*/scenario.json"):
        folder, sc = file.parent, json.loads(file.read_text())
        created = sc.get("created") or f"{datetime.fromtimestamp(file.stat().st_mtime):%Y-%m-%d %H:%M}"
        title = sc.get("title", folder.name).replace("|", "\\|")
        rows.append(f"| {created} | {title} | [{folder.name}]({folder.name}/) "
                    f"| {sc.get('mode', '')} | {sc.get('status', '')} | {latest_recording(folder)} |")
    rows.sort(reverse=True)     # rows start with the creation date

    (REPO / "scenarios" / "INDEX.md").write_text(
        "# Scenarios\n\nNewest first. Generated by `osc.py`, do not edit by hand.\n\n"
        "| Created | Title | Folder | Mode | Status | Latest recording |\n|---|---|---|---|---|---|\n"
        + "\n".join(rows) + "\n")


def latest_recording(folder) -> str:
    """e.g. "[2026-11-25 18:23](<slug>/runs/<run>/video.mp4) passed", or "–" if never recorded."""
    runs = [(json.loads(file.read_text()), file.parent) for file in folder.glob("runs/*/run.json")]
    if not runs:
        return "–"
    last, run_dir = max(runs, key=lambda r: r[0].get("date", ""))
    when = last.get("date", "").replace("T", " ")[:16]
    return f"[{when}]({run_dir.relative_to(folder.parent)}/video.mp4) {'passed' if last.get('ok') else 'FAILED'}"


# ===== Databases ===============================================================================

def db_name(slug: str):
    return f"osc_{slug.replace('-', '_')}"


def list_dbs() -> list[str]:
    out = subprocess.run(["psql", "-lqt"], capture_output=True, text=True).stdout
    return [line.split("|")[0].strip() for line in out.splitlines()]


def drop_db(db):
    subprocess.run(["dropdb", "--if-exists", db], check=True)
    shutil.rmtree(FILESTORE / db, ignore_errors=True)


def clone_db(src, dst):
    drop_db(dst)
    subprocess.run(["createdb", "-T", src, dst], check=True)
    if (FILESTORE / src).exists():
        shutil.copytree(FILESTORE / src, FILESTORE / dst)


def build_db(db: str, sc: Scenario, folder: str):
    """Fresh database: install the modules, then run setup.py and QUIET_UI."""
    drop_db(db)
    print(f"Installing {sc['modules']} in {db} ...")
    subprocess.run(odoo_bin(db, "-i", ",".join(sc["modules"]), "--stop-after-init"), check=True)
    print("Seeding data (setup.py) ...")
    odoo_shell(db, setup_code(folder) + QUIET_UI)


def seed_snapshot(db: str, sc: Scenario, folder: str) -> str:
    """Seeded database that dry runs copy. Its name holds a fingerprint of everything that shapes it, so a
    change of modules, setup.py or Odoo code builds a new one (and drops the old one)."""
    fingerprint = hashlib.sha1(
        json.dumps(sorted(sc["modules"])).encode()
        + setup_code(folder).encode()
        + QUIET_UI.encode()
        + odoo_code_state(),
    ).hexdigest()[:8]
    seed = f"{db}_seed_{fingerprint}"

    existing = list_dbs()
    if seed not in existing:
        for old in existing:
            if old.startswith(f"{db}_seed_"):
                drop_db(old)
        build_db(seed, sc, folder)
    return seed


def setup_code(folder) -> str:
    setup = folder / "setup.py"
    return setup.read_text() if setup.exists() else ""


def odoo_code_state() -> bytes:
    """Current commit + uncommitted changes of both repos: any pull, checkout or local edit changes it."""
    state = b""
    for repo in (CONFIG["community"], CONFIG["enterprise"]):
        for git_command in (["rev-parse", "HEAD"], ["diff", "HEAD"]):
            state += subprocess.run(["git", "-C", repo, *git_command], capture_output=True, check=True).stdout
    return state


# ===== Odoo ====================================================================================

def odoo_version() -> str:
    """e.g. "20.0", read from the community sources."""
    release = {}
    exec((Path(CONFIG["community"]) / "odoo/release.py").read_text(), release)
    return release["version"]


def odoo_bin(db, *args, sub=()):
    """odoo-bin command line on database db, e.g. odoo_bin(db, "-i", "sale") or odoo_bin(db, sub=["shell"])."""
    return [
        CONFIG["python"], f"{CONFIG['community']}/odoo-bin", *sub,
        f"--addons-path={CONFIG['community']}/addons,{CONFIG['enterprise']}",
        f"--data-dir={DATA_DIR}", "-d", db, "--log-level=warn", *args,
    ]


def odoo_shell(db, code):
    """Run Python code in `odoo-bin shell` (`env` is available), then commit."""
    subprocess.run(odoo_bin(db, sub=["shell"]), input=code + "\nenv.cr.commit()\n", text=True, check=True)


def ensure_port_free():
    """Otherwise the browser would silently talk to whatever Odoo already runs on that port."""
    with socket.socket() as sock:
        if sock.connect_ex(("localhost", int(PORT))) == 0:
            sys.exit(f"Port {PORT} is already in use (another Odoo server?): set a free port in {REPO}/config.toml")


@contextmanager
def odoo_server(db: str, log_path: Path):
    """Run an Odoo server on db for the duration of a `with` block."""
    with open(log_path, "w") as log:
        server = subprocess.Popen(
            odoo_bin(db, f"--http-port={PORT}", f"--db-filter=^{db}$", "--max-cron-threads=0"),
            stdout=log, stderr=subprocess.STDOUT)
        try:
            wait_until_ready(server, log_path)
            yield
        finally:
            server.terminate()
            server.wait()


def wait_until_ready(server: subprocess.Popen, log_path: Path):
    """Wait up to 2 minutes for the server to answer. If it doesn't, exit with the end of its log."""
    for _ in range(120):
        if server.poll() is not None:       # it stopped: no use waiting
            break
        try:
            urllib.request.urlopen(f"{URL}/web/health", timeout=1)
            return
        except OSError:
            time.sleep(1)
    tail = "".join(
        Path(log_path)
        .read_text(encoding="utf-8", errors="replace")
        .splitlines(keepends=True)[-30:],
    )
    sys.exit(f"{tail}\nOdoo server did not start (last lines of {log_path} above)")


# ===== Browser =================================================================================

def play_in_browser(sc: Scenario, db: str, tmp: Path, record: bool) -> tuple[list[dict], str | None]:
    """Play the steps in Chromium. Returns the step log and the raw video (None when not recording)."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(slow_mo=PACE[sc["mode"]]["slow_mo"])
        context = browser.new_context(
            viewport=SCREEN,
            storage_state=login_off_camera(browser, sc, db, tmp),
            record_video_dir=tmp / "raw" if record else None,
            record_video_size=SCREEN,
        )
        context.add_init_script(OVERLAY_JS)
        page = context.new_page()
        page.goto(f"{URL}/odoo")
        player = Player(page, sc, db, tmp)
        player.settle()
        steps = player.play()
        page.wait_for_timeout(1500)         # a last look at the result
        raw_video = page.video.path() if page.video else None
        context.close()                     # finishes writing the video
        browser.close()
    return steps, raw_video


def login_off_camera(browser: Browser, sc: Scenario, db: str, tmp: Path):
    """Log in as start_as in an unrecorded window and return its session, so the video starts logged in
    (and Odoo has already built its asset bundles)."""
    context = browser.new_context(viewport=SCREEN)
    page = context.new_page()
    Player(page, sc, db, tmp).login(sc.get("start_as", "admin"))
    page.wait_for_timeout(2000)
    session = context.storage_state()
    context.close()
    return session


class Player:
    """Plays the steps on a page and logs what happened at each one."""

    def __init__(self, page: Page, sc: Scenario, db: str, tmp: Path):
        self.page, self.sc, self.db, self.tmp = page, sc, db, tmp
        self.pace = PACE[sc["mode"]]
        self.pending_rpcs = set()           # see settle()
        self.console_errors = []
        page.on("request", lambda r: r.resource_type in ("xhr", "fetch") and self.pending_rpcs.add(r))
        page.on("requestfinished", lambda r: self.pending_rpcs.discard(r))
        page.on("requestfailed", lambda r: self.pending_rpcs.discard(r))
        page.on("console", lambda message: message.type == "error" and self.console_errors.append(message.text))
        page.on("pageerror", lambda error: self.console_errors.append(str(error)))

    # ----- Steps

    def play(self) -> list[dict]:
        """Play every step, stopping at the first failure. Returns one run.json entry per step played."""
        log = []
        steps = self.sc["steps"]
        for i, step in enumerate(steps, 1):
            self.show_caption(step.get("caption", ""), i, len(steps))
            entry = self.play_step(i, step)
            log.append(entry)
            print(f"  [{'ok' if entry['ok'] else 'FAIL'}] {i}. {entry['caption'] or entry['action']}")
            if not entry["ok"]:
                break
            self.page.wait_for_timeout(step.get("pause", self.pace["pause"]) * 1000)
        self.show_caption("")
        return log

    def play_step(self, i, step: Step) -> dict:
        """Do one step, then note how long it took and what it left on screen."""
        entry = {
            "step": i,
            "caption": step.get("caption"),
            "action": step.get("action", "pause"),
            "target": step.get("target"),
            "ok": True,
        }
        self.console_errors.clear()
        start = time.time()
        try:
            self.do(step)
            entry["settle_seconds"] = self.settle()
        except Exception as error:         # keep the video so far and report it; play() stops there
            entry.update(ok=False, error=str(error).strip().split("\n")[0] or type(error).__name__)
        entry["seconds"] = round(time.time() - start, 2)
        entry.update(self.on_screen())
        if not entry["ok"]:                 # outside the scenario folder: only to debug the failure
            entry["failure_screenshot"] = str(self.tmp / "failure.png")
            self.page.screenshot(path=entry["failure_screenshot"])
        return entry

    def do(self, step: Step):
        action, target, value = step.get("action", "pause"), step.get("target"), step.get("value")
        if action == "goto":
            self.page.goto(URL + target)
        elif action == "click":
            self.point_at(target).click()
        elif action == "fill":
            self.type_into(target, str(value))
        elif action == "select":
            self.point_at(target).select_option(label=str(value))
        elif action == "press":
            self.page.keyboard.press(value)
        elif action == "login":
            self.login(value)
        elif action == "wait" and target:
            self.page.locator(target).first.wait_for(state="visible", timeout=30000)
        elif action == "wait":
            self.page.wait_for_timeout(float(value or 1) * 1000)
        elif action == "server":            # off camera, e.g. run a cron or move time forward
            odoo_shell(self.db, value)
            self.page.reload()
        elif action != "pause":             # pause: only the caption shows
            raise ValueError(f"unknown action {action!r}")

    def login(self, login):
        """Log in through the login form, on camera. The password comes from the scenario's users."""
        password = self.sc.get("users", {}).get(login, {}).get("password", login)
        self.page.context.clear_cookies()
        self.page.goto(f"{URL}/web/login")
        self.type_into("input[name=login]", login)
        self.point_at("input[name=password]").fill(password)
        self.point_at("button[type=submit]").click()
        self.page.wait_for_url("**/odoo**", timeout=60000)

    # ----- Building blocks

    def point_at(self, target):
        """Wait for target, scroll to it and glide the mouse onto it. Returns its locator."""
        element = self.page.locator(target).first
        element.wait_for(state="visible", timeout=15000)
        element.scroll_into_view_if_needed()
        box = element.bounding_box()
        if box:
            self.page.mouse.move(
                box["x"] + box["width"] / 2, box["y"] + box["height"] / 2,
                steps=self.pace["mouse_steps"],
            )
        return element

    def type_into(self, target, text):
        """Click a field, clear it and type text: key by key in demo mode, all at once in test mode."""
        field = self.point_at(target)
        field.click()
        field.fill("")
        if self.pace["type_delay"]:
            field.press_sequentially(text, delay=self.pace["type_delay"])
        else:
            field.fill(text)

    def settle(self, timeout=20):
        """Wait until Odoo is idle (no RPC in flight, no loading indicator for 0.4 s). Returns seconds waited."""
        start = time.time()
        quiet_since = None
        while time.time() - start < timeout:
            busy = self.pending_rpcs or self.page.locator(".o_loading_indicator, .o_blockUI").count()
            if busy:
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.time()
            elif time.time() - quiet_since > 0.4:
                break
            self.page.wait_for_timeout(100)
        return round(time.time() - start, 2)

    def on_screen(self) -> dict:
        """What Odoo shows after a step. The friction report is built from it."""
        def texts(selector):
            return self.page.locator(selector).all_inner_texts()
        return {
            "dialogs": texts(".modal-title"),
            "error_dialogs": texts(".o_error_dialog"),
            "notifications": texts(".o_notification"),
            "console_errors": list(self.console_errors),
        }

    def show_caption(self, text, i=0, n=0):
        """Caption bar from overlay.js, with "Step i / n" above the text when n is given."""
        try:
            self.page.evaluate("([text, i, n]) => window.__osc?.caption(text, i, n)", [text, i, n])
        except Exception:
            pass    # the page is navigating; overlay.js mounts again on the new page


# ===== Video ===================================================================================

def save_mp4(raw_video, mp4, title, comment):
    """Convert Playwright's webm into an mp4 that plays everywhere, then delete the raw recordings."""
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", raw_video,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-metadata", f"title={title}", "-metadata", f"comment={comment}",
        str(mp4),
    ], check=True)
    shutil.rmtree(Path(raw_video).parent, ignore_errors=True)


if __name__ == "__main__":
    main()
