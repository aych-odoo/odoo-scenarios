import os
from typing import TypedDict

from helpers import REPO, load_config


class Pace(TypedDict):
    """How fast a mode plays."""
    slow_mo: int        # ms added to every browser action
    type_delay: int     # ms between typed keys (0 = paste at once)
    pause: float        # seconds to hold after each step
    mouse_steps: int    # how smoothly the cursor glides


class Screen(TypedDict):
    width: int
    height: int


CONFIG: dict[str, str] = load_config()     # config.toml; all values are strings
# OSC_PORT: set by `./osc session` for its own server (config port + 1), so dry runs can run beside it.
PORT = os.environ.get("OSC_PORT") or CONFIG.get("port", "8070")
URL = f"http://localhost:{PORT}"
# Odoo's data_dir for our databases only (passed as --data-dir): attachments, sessions, downloaded apps.
# Your own Odoo's ~/.local/share/Odoo stays untouched, and deleting this folder removes it all.
DATA_DIR = REPO / ".odoo-data"
FILESTORE = DATA_DIR / "filestore"         # attachments of database X: FILESTORE / X
SCREEN: Screen = {"width": 1920, "height": 1080}

PACE: dict[str, Pace] = {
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
