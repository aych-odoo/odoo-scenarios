import shutil
import subprocess
import sys
import time
from pathlib import Path

from helpers import REPO, say
from scenarios import Scenario, Step, StepResult
from server import odoo_shell
from settings import PACE, SCREEN, URL

try:
    from playwright.sync_api import (
        Browser,
        BrowserContext,
        Locator,
        Page,
        Request,
        StorageState,
        sync_playwright,
    )
    from playwright.sync_api import Error as PlaywrightError
except ModuleNotFoundError:
    sys.exit(f"Playwright is not installed in {sys.executable} (python in {REPO}/config.toml).\n"
             f"Run {REPO}/scripts/init.py: it installs it, or lets you choose another Python.")

OVERLAY_JS = (Path(__file__).resolve().parent / "overlay.js").read_text()   # fake cursor + captions


# ===== Browser =================================================================================

def play_in_browser(
    sc: Scenario, db: str, tmp: Path, record: bool, stop_after: int | None = None, quick: bool = False,
) -> tuple[list[StepResult], str | None]:
    """Play the steps in Chromium (up to stop_after). Returns the step log and the raw video (None when not
    recording). quick (dry runs): shorter timeouts, see Player."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(slow_mo=PACE[sc["mode"]]["slow_mo"])
        context, page = open_page(browser, sc, db, tmp, record)
        player = Player(page, sc, db, tmp, quick)
        player.settle()
        steps = player.play(stop_after)
        page.wait_for_timeout(1500)         # a last look at the result
        raw_video = page.video.path() if page.video else None
        context.close()                     # finishes writing the video
        browser.close()
    return steps, raw_video


def open_page(browser: Browser, sc: Scenario, db: str, tmp: Path, record: bool) -> tuple[BrowserContext, Page]:
    """The window the steps play in (recordings and ./osc session): logged in as start_as, with overlay.js,
    on /odoo."""
    context = browser.new_context(
        viewport=SCREEN,
        storage_state=login_off_camera(browser, sc, db, tmp),
        record_video_dir=tmp / "raw" if record else None,
        record_video_size=SCREEN,
    )
    context.add_init_script(OVERLAY_JS)
    # Odoo opens some pages in a new tab (Preview, Customer Preview). The video records a single tab,
    # so open them in the same tab instead.
    context.add_init_script("window.open = (url) => { if (url) window.location.assign(url); return window; };")
    page = context.new_page()
    page.goto(f"{URL}/odoo")
    return context, page


def login_off_camera(browser: Browser, sc: Scenario, db: str, tmp: Path) -> StorageState:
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

    def __init__(self, page: Page, sc: Scenario, db: str, tmp: Path, quick: bool = False) -> None:
        """quick (dry runs and ./osc session): a missing target fails after 8-10 s instead of 15-30 s. Those only
        check the steps, and a wrong selector is their most common failure. A step's own "timeout" wins."""
        self.page, self.sc, self.db, self.tmp = page, sc, db, tmp
        self.pace = PACE[sc["mode"]]
        self.find_timeout = 8.0 if quick else 15.0      # point_at: the target of a click, fill or select
        self.wait_timeout = 10.0 if quick else 30.0     # a "wait" step, and Playwright's own actions
        page.set_default_timeout(self.wait_timeout * 1000)
        self.pending_rpcs: set[Request] = set()     # see settle()
        self.console_errors: list[str] = []
        page.on("request", lambda r: r.resource_type in ("xhr", "fetch") and self.pending_rpcs.add(r))
        page.on("requestfinished", lambda r: self.pending_rpcs.discard(r))
        page.on("requestfailed", lambda r: self.pending_rpcs.discard(r))
        page.on("console", lambda message: message.type == "error" and self.console_errors.append(message.text))
        page.on("pageerror", lambda error: self.console_errors.append(str(error)))

    # ----- Steps

    def play(self, stop_after: int | None = None) -> list[StepResult]:
        """Play every step (or the first stop_after ones, then save the page as stop.png/.html), stopping at
        the first failure. Returns one run.json entry per step played."""
        log: list[StepResult] = []
        steps = self.sc["steps"]
        for step_number, step in enumerate(steps[:stop_after], start=1):
            self.show_caption(step.get("caption", ""), step_number, len(steps))
            entry = self.play_step(step_number, step)
            log.append(entry)
            say(f"  [{'ok' if entry['ok'] else 'FAIL'}] {step_number}. {entry['caption'] or entry['action']}")
            if not entry["ok"]:
                break
            self.page.wait_for_timeout(step.get("pause", self.pace["pause"]) * 1000)
        else:
            if stop_after:
                self.save_page("stop")
        self.show_caption("")
        return log

    def play_step(self, i: int, step: Step) -> StepResult:
        """Do one step, then note how long it took and what it left on screen."""
        entry: StepResult = {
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
            entry["ok"] = False
            entry["error"] = str(error).strip().split("\n")[0] or type(error).__name__
        entry["seconds"] = round(time.time() - start, 2)
        entry.update(self.on_screen())
        if not entry["ok"]:                 # outside the scenario folder: only to debug the failure
            entry["failure_screenshot"], entry["failure_html"] = self.save_page("failure")
        return entry

    def save_page(self, name: str) -> tuple[str, str]:
        """Screenshot and HTML of the current page as <tmp>/<name>.png and .html (the HTML shows the real
        selectors, buttons and field names when a step can't find its target)."""
        png, html = self.tmp / f"{name}.png", self.tmp / f"{name}.html"
        try:
            self.page.screenshot(path=png)
            html.write_text(self.page.content())
        except PlaywrightError as error:    # e.g. the page is navigating: keep whatever was saved
            html.write_text(f"<!-- could not save the page: {error} -->")
        return str(png), str(html)

    def do(self, step: Step) -> None:
        action, target, value = step.get("action", "pause"), step.get("target", ""), str(step.get("value", ""))
        timeout = step.get("timeout")
        if action == "goto":
            self.page.goto(URL + target)
        elif action == "click":
            self.point_at(target, timeout).click()
        elif action == "fill":
            self.type_into(target, value, timeout)
        elif action == "select":
            self.point_at(target, timeout).select_option(label=value)
        elif action == "press":
            self.page.keyboard.press(value)
        elif action == "login":
            self.login(value)
        elif action == "wait" and target:
            self.page.locator(target).first.wait_for(state="visible", timeout=(timeout or self.wait_timeout) * 1000)
        elif action == "wait":
            self.page.wait_for_timeout(float(value or 1) * 1000)
        elif action == "server":            # off camera, e.g. run a cron or move time forward
            odoo_shell(self.db, value)
            self.page.reload()
        elif action != "pause":             # pause: only the caption shows
            raise ValueError(f"unknown action {action!r}")

    def login(self, login: str) -> None:
        """Log in through the login form, on camera. The password comes from the scenario's users."""
        password = self.sc.get("users", {}).get(login, {}).get("password", login)
        self.page.context.clear_cookies()
        self.page.goto(f"{URL}/web/login")
        # after a first login, Odoo shows "Choose a user" (remembered users) instead of the login field
        self.page.wait_for_load_state("networkidle")
        if self.page.locator(".o_user_switch").is_visible():
            self.point_at(".o_user_switch button:has-text('Use another user')").click()
        self.type_into("input[name=login]", login)
        self.point_at("input[name=password]").fill(password)
        self.point_at("form.oe_login_form button[type=submit]").click()
        # internal users land on /odoo, portal users (customers) on /my
        self.page.wait_for_url(lambda url: "/odoo" in url or "/my" in url, timeout=60000)

    # ----- Building blocks

    def point_at(self, target: str, timeout: float | None = None) -> Locator:
        """Wait for target (timeout in seconds, default find_timeout), scroll to it and glide the mouse onto it.
        Returns its locator."""
        element = self.page.locator(target).first
        element.wait_for(state="visible", timeout=(timeout or self.find_timeout) * 1000)
        element.scroll_into_view_if_needed()
        box = element.bounding_box()
        if box:
            self.page.mouse.move(
                box["x"] + box["width"] / 2, box["y"] + box["height"] / 2,
                steps=self.pace["mouse_steps"],
            )
        return element

    def type_into(self, target: str, text: str, timeout: float | None = None) -> None:
        """Click a field, clear it and type text: key by key in demo mode, all at once in test mode."""
        field = self.point_at(target, timeout)
        field.click()
        field.fill("")
        if self.pace["type_delay"]:
            field.press_sequentially(text, delay=self.pace["type_delay"])
        else:
            field.fill(text)

    def settle(self, timeout: float = 20) -> float:
        """Wait until Odoo is idle (no RPC in flight, no loading indicator for 0.4 s). Returns seconds waited."""
        start = time.time()
        quiet_since: float | None = None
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

    def on_screen(self) -> StepResult:
        """What Odoo shows after a step. The friction report is built from it."""
        def texts(selector: str) -> list[str]:
            return self.page.locator(selector).all_inner_texts()
        return {
            "dialogs": texts(".modal-title"),
            "error_dialogs": texts(".o_error_dialog"),
            "notifications": texts(".o_notification"),
            "console_errors": list(self.console_errors),
        }

    def show_caption(self, text: str, i: int = 0, n: int = 0) -> None:
        """Caption bar from overlay.js, with "Step i / n" above the text when n is given."""
        try:
            self.page.evaluate("([text, i, n]) => window.__osc?.caption(text, i, n)", [text, i, n])
        except Exception:
            pass    # the page is navigating; overlay.js mounts again on the new page


# ===== Video ===================================================================================

def save_mp4(raw_video: str, mp4: Path, title: str, comment: str) -> None:
    """Convert Playwright's webm into an mp4 that plays everywhere, then delete the raw recordings."""
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", raw_video,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-metadata", f"title={title}", "-metadata", f"comment={comment}",
        str(mp4),
    ], check=True)
    shutil.rmtree(Path(raw_video).parent, ignore_errors=True)
