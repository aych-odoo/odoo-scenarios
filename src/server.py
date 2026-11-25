import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from helpers import REPO
from settings import CONFIG, DATA_DIR, PORT, URL


def odoo_version() -> str:
    release: dict[str, Any] = {}
    exec((Path(CONFIG["community"]) / "odoo/release.py").read_text(), release)
    return release["version"]


def odoo_bin(db: str, *args: str, shell: bool = False) -> list[str]:
    """odoo-bin command line on database db, e.g. odoo_bin(db, "-i", "sale"), or `odoo-bin shell` with shell=True."""
    sub: list[str] = []
    if shell:
        sub.append("shell")     # not sub += "shell": that adds the letters s, h, e, l, l
    return [
        CONFIG["python"], f"{CONFIG['community']}/odoo-bin", *sub,
        f"--addons-path={CONFIG['community']}/addons,{CONFIG['enterprise']}",
        f"--data-dir={DATA_DIR}", "-d", db, "--log-level=warn", *args,
    ]


def odoo_shell(db: str, code: str) -> None:
    subprocess.run(
        odoo_bin(db, shell=True),
        input=code + "\nenv.cr.commit()\n",
        text=True,
        check=True,
    )


def ensure_port_free() -> None:
    with socket.socket() as sock:
        if sock.connect_ex(("localhost", int(PORT))) == 0:
            sys.exit(f"Port {PORT} is already in use (another Odoo server?): set a free port in {REPO}/config.toml")


@contextmanager
def odoo_server(db: str, log_path: Path) -> Generator[None]:
    """Run an Odoo server on db for the duration of a `with` block."""
    with open(log_path, "w", encoding="utf-8") as log:
        server = subprocess.Popen(
            odoo_bin(db, f"--http-port={PORT}", f"--db-filter=^{db}$", "--max-cron-threads=0"),
            stdout=log, stderr=subprocess.STDOUT)
        try:
            wait_until_ready(server, log_path)
            yield
        finally:
            server.terminate()
            server.wait()


def wait_until_ready(server: subprocess.Popen[bytes], log_path: Path) -> None:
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
