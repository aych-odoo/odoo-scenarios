"""./osc session: one Odoo server and one browser kept running between commands, to try steps one at a time
while drafting a scenario.

A dry run starts from scratch every time (copy the database, setup.py, start Odoo, start Chromium, log in,
replay every step from step 1), so trying one new selector costs a minute. A session pays that once, then
each step costs seconds:

    ./osc session start <slug>      # fresh database + setup.py, Odoo + Chromium stay running in the background
    ./osc session play 1-24         # play steps 1-24 of scenario.json in the live browser
    ./osc session do '<step JSON>'  # try one step (or a list) in the live browser; '-' reads it from stdin
    ./osc session look              # screenshot + HTML of the current page
    ./osc session steps             # the steps that passed since start/reset, ready for scenario.json
    ./osc session reset             # fresh database again (re-runs setup.py), back to the start
    ./osc session stop

Every command answers with the result of each step and a screenshot + HTML of the page afterwards. Steps
run with the same Player as recordings (same selectors, waits, clicks), at test pace with quick timeouts.

Only one session runs at a time. It uses its own database (osc_session_<slug>) and port (config port + 1),
so `./osc run <slug> --dry` can check the result on a fresh database while the session keeps running.
It stops by itself after an hour without commands. Its files are in .odoo-data/session/.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from databases import clone_db, db_name, install_snapshot, seed_data
from helpers import die, say
from player import Player, open_page, sync_playwright
from scenarios import Step, StepResult, load_scenario
from server import ensure_port_free, odoo_server
from settings import (  # URL/PORT: the session's own port in _serve (OSC_PORT)
    CONFIG,
    DATA_DIR,
    PACE,
    URL,
)

SESSION_DIR = DATA_DIR / "session"
SOCKET = SESSION_DIR / "sock"           # the background process listens here
STATE = SESSION_DIR / "state.json"      # {"slug", "pid", "port", "db", "ready"}
LOG = SESSION_DIR / "session.log"       # output of the background process (install, setup.py, errors)
IDLE_SECONDS = 3600
Request = dict[str, Any]


# ===== Commands (the client side: each ./osc session call) ======================================

def command(action: str, arg: str | None) -> None:
    if action == "start":
        if not arg:
            die("./osc session start <slug>")
        start(arg)
    elif action == "stop":
        stop()
    elif action == "do":
        if not arg:
            die("./osc session do '<step JSON or list of steps>'   (or '-' to read it from stdin)")
        text = sys.stdin.read() if arg == "-" else arg
        try:
            steps = json.loads(text)
        except json.JSONDecodeError as error:
            die(f"Not valid JSON ({error}). Tip: pass it on stdin with a quoted heredoc: do - <<'EOF' ... EOF")
        show(ask({"op": "do", "steps": steps if isinstance(steps, list) else [steps]}))
    elif action == "play":
        # "" → all, "5" → step 5, "1-24" → steps 1 to 24, "30-" → step 30 to the end
        first, dash, last = (arg or "").partition("-")
        to = int(last) if last else (int(first) if first and not dash else None)
        show(ask({"op": "play", "from": int(first) if first else 1, "to": to}))
    elif action in ("look", "steps", "reset"):
        show(ask({"op": action}))
    else:
        die(f"Unknown session action {action!r}: start, do, play, look, steps, reset or stop.")


def start(slug: str) -> None:
    load_scenario(slug, dry=True)       # exits if the scenario doesn't exist
    if running():
        say("Stopping the running session first ...")
        stop()
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    for old in SESSION_DIR.iterdir():   # screenshots and logs of the previous session
        if old.is_file() or old.is_socket():
            old.unlink()
    port = str(int(CONFIG.get("port", "8070")) + 1)
    with open(LOG, "w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("osc.py")), "session", "_serve", slug],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "OSC_PORT": port},
            start_new_session=True,     # keeps running after this command returns
        )
    say(f"Starting a session for {slug} on port {port} (log: {LOG}) ...")
    shown = 0
    while not read_state().get("ready"):
        text = LOG.read_text(encoding="utf-8", errors="replace")
        for line in text[shown:].splitlines():          # install / setup.py progress
            say(f"  {line}")
        shown = len(text)
        if process.poll() is not None:
            die(f"The session did not start (log above, also in {LOG}).")
        time.sleep(1)
    show(ask({"op": "look"}))


def stop() -> None:
    state = read_state()
    if not state:
        say("No session running.")
        return
    try:
        ask({"op": "stop"}, timeout=30)
    except (OSError, SystemExit):
        pid = state.get("pid")
        if pid:     # not answering: stop it the hard way (its Odoo server is in the same process group)
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for path in (STATE, SOCKET):
        path.unlink(missing_ok=True)
    say(f"Session stopped (its database {state.get('db')} is kept for inspection).")


def running() -> bool:
    pid = read_state().get("pid")
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def read_state() -> dict[str, Any]:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def ask(request: Request, timeout: float | None = None) -> dict[str, Any]:
    """Send a request to the background process and return its answer."""
    if not running():
        die("No session running: start one with ./osc session start <slug>")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(timeout)
        sock.connect(str(SOCKET))
        sock.sendall(json.dumps(request).encode())
        sock.shutdown(socket.SHUT_WR)
        data = b"".join(iter(lambda: sock.recv(65536), b""))
    if not data:
        die(f"The session stopped while answering: see {LOG} and {SESSION_DIR / 'odoo.log'}")
    return json.loads(data)


def show(answer: dict[str, Any]) -> None:
    """Print an answer: one line per step, then the page it left."""
    if answer.get("error"):
        die(answer["error"])
    for entry in answer.get("results", []):
        label = entry.get("caption") or f"{entry.get('action')} {entry.get('target') or ''}".strip()
        say(f"  [{'ok' if entry['ok'] else 'FAIL'}] {entry['step']}. {label}  ({entry.get('seconds', 0)} s)")
        if not entry["ok"]:
            say(f"       error: {entry.get('error')}")
        for key in ("dialogs", "error_dialogs", "notifications"):
            texts = [" ".join(t.split())[:200] for t in entry.get(key) or []]
            if texts:
                say(f"       {key}: {texts}")
        for error in (entry.get("console_errors") or [])[:3]:
            say(f"       console error: {error.splitlines()[0][:200]}")
    if "steps" in answer:
        say(json.dumps(answer["steps"], ensure_ascii=False, indent=2))
    if answer.get("message"):
        say(answer["message"])
    if answer.get("url"):
        say(f"Page: {answer['url']}")
        say(f"Screenshot: {answer['screenshot']}   HTML: {answer['html']}")
    if answer.get("results") and not all(entry["ok"] for entry in answer["results"]):
        sys.exit(1)


# ===== The background process (./osc session _serve <slug>) ====================================
#
# Two loops, two lifetimes:
#   serve()            outer loop: one pass per fresh database. The first pass is `start`, then one more
#                      after every `reset`.
#   answer_requests()  inner loop: one request after another, while that pass's Odoo and Chromium run.
#
# A reset can't happen inside the inner loop: Postgres can't copy over a database that Odoo still has open.
# So the inner loop returns "reset", the pass ends (that stops Odoo and closes Chromium), and serve() starts
# the next pass on a fresh copy. The client that asked for the reset keeps waiting on its connection
# (pending_reset) until the new pass is ready, so `./osc session reset` returns only once it can be used.

def serve(slug: str) -> None:
    """Run the session until stop or an hour without commands."""
    session = Session(slug)
    try:
        while session.run_one_database() == "reset":
            pass        # each pass is a fresh database: see the comment above
    finally:
        session.close()


class Session:
    """What lives across resets (socket, state, screenshot numbering), plus the current pass's browser."""

    def __init__(self, slug: str) -> None:
        self.slug = slug
        self.db = db_name(f"session-{slug}")
        ensure_port_free()
        SOCKET.unlink(missing_ok=True)
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(SOCKET))
        self.listener.listen()
        self.listener.settimeout(IDLE_SECONDS)      # accept() raises TimeoutError after an idle hour
        self.state: dict[str, Any] = {
            "slug": slug, "pid": os.getpid(), "port": os.environ.get("OSC_PORT"), "db": self.db,
        }
        write_state(self.state, ready=False)        # `start` waits for ready: true
        self.pending_reset: socket.socket | None = None     # the client waiting for its reset to finish
        self.shot = 0       # screenshots 001.png, 002.png ... count over the whole session, across resets
        # Set by run_one_database() for the current pass:
        self.folder: Path
        self.player: Player
        self.passed: list[Step]     # steps that passed in this pass (./osc session steps)

    def run_one_database(self) -> str:
        """One pass: fresh database + setup.py, Odoo + Chromium, then requests until "reset" or "stop"."""
        sc, self.folder = load_scenario(self.slug, dry=True)    # read again each pass: setup.py may have changed
        clone_db(install_snapshot(sc), self.db)
        seed_data(self.db, self.folder)
        self.passed = []
        # Leaving this block (return) stops Odoo and closes Chromium, which the next clone_db needs.
        with odoo_server(self.db, SESSION_DIR / "odoo.log"), sync_playwright() as playwright:
            browser = playwright.chromium.launch(slow_mo=PACE[sc["mode"]]["slow_mo"])
            _context, page = open_page(browser, sc, self.db, SESSION_DIR, record=False)
            self.player = Player(page, sc, self.db, SESSION_DIR, quick=True)
            self.player.settle()
            write_state(self.state, ready=True)
            say(f"Ready: Odoo on {URL}, database {self.db}.")
            if self.pending_reset:      # this pass was a reset: its client has been waiting, answer it now
                reply(self.pending_reset, self.snapshot({"message": "Fresh database, setup.py run again."}))
                self.pending_reset = None
            return self.answer_requests()

    def answer_requests(self) -> str:
        """The inner loop: one request per connection, answered in order. Returns "reset" or "stop"."""
        while True:
            try:
                conn, _ = self.listener.accept()
            except TimeoutError:
                say("An hour without commands: stopping.")
                return "stop"
            request = json.loads(b"".join(iter(lambda: conn.recv(65536), b"")) or b"{}")
            op = request.get("op")
            if op == "stop":
                reply(conn, {"message": "Stopped."})
                return "stop"
            if op == "reset":
                write_state(self.state, ready=False)
                self.pending_reset = conn       # not answered here: the next pass answers it once ready
                return "reset"
            try:
                answer = self.answer(op, request)
            except Exception as error:          # a broken request must not end the session
                answer = {"error": f"{type(error).__name__}: {error}"}
            reply(conn, answer)

    def answer(self, op: str | None, request: Request) -> dict[str, Any]:
        """do, play, look and steps: everything that runs on the current browser."""
        if op == "do":
            return self.play(request["steps"], first_number=1)
        if op == "play":
            # scenario.json as it is now on disk, as written (not load_scenario, which zeroes the pauses):
            # `steps` must give the steps back unchanged.
            steps = json.loads((self.folder / "scenario.json").read_text())["steps"]
            first, last = request["from"], request["to"] or len(steps)
            return self.play(steps[first - 1:last], first_number=first)
        if op == "look":
            return self.snapshot({})
        if op == "steps":
            return {"steps": self.passed, "message": f"{len(self.passed)} steps passed since start/reset."}
        return {"error": f"unknown request {op!r}"}

    def play(self, steps: list[Step], first_number: int) -> dict[str, Any]:
        """Play steps with the same Player as recordings, stopping at the first failure, which leaves the
        browser where it failed so the step can be retried."""
        results: list[StepResult] = []
        for number, step in enumerate(steps, start=first_number):
            entry = self.player.play_step(number, step)
            entry.pop("failure_screenshot", None)       # the answer has its own screenshot (snapshot below)
            entry.pop("failure_html", None)
            results.append(entry)
            if not entry["ok"]:
                break
            self.passed.append(step)
        return self.snapshot({"results": results})

    def snapshot(self, answer: dict[str, Any]) -> dict[str, Any]:
        """Add a numbered screenshot + HTML of the current page, and its URL, to an answer."""
        self.shot += 1
        answer["screenshot"], answer["html"] = self.player.save_page(f"{self.shot:03d}")
        answer["url"] = self.player.page.url
        return answer

    def close(self) -> None:
        """Once the session ends: no socket or state file left behind, so the client sees it stopped."""
        self.listener.close()
        SOCKET.unlink(missing_ok=True)
        STATE.unlink(missing_ok=True)


def reply(conn: socket.socket, answer: dict[str, Any]) -> None:
    with conn:
        conn.sendall(json.dumps(answer, ensure_ascii=False).encode())


def write_state(state: dict[str, Any], ready: bool) -> None:
    STATE.write_text(json.dumps({**state, "ready": ready}))
