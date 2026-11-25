# Environment problems (runner fails before the steps start)

The machine is broken, not the scenario, when `./osc` (`src/osc.py`) fails before any step plays with: an import error, a `psql`/`createdb` error, "Odoo server did not start" with a machine-level cause in the log tail (missing package, port, permissions), or Playwright failing to launch the browser. Errors from the module install or `setup.py` code are usually scenario bugs: fix those yourself.

## Rules
- Do not retry in a loop and do not change the scenario to work around it.
- Never run `sudo`, `apt` or `pip` yourself. It is the user's machine, and the sandbox usually can't.
- Don't fix the machine any other way either: don't kill whatever is using the port (it may be the user's dev server), don't drop databases other than `osc_*`, don't run git in the Odoo repos (no stash, switch, pull), and don't edit files outside this repo. `config.toml` only with the user's OK.
- Tell the user in plain words what is missing and give the exact command to paste into a normal terminal (outside Claude). Fill in the real values: `<repo>` is the absolute path of this project folder, `<python>` and `<community>` come from `config.toml`. Say when a command will ask for their password. Retry once they say it's done.

## What to tell the user
Check the rows in order; the first match wins.

| What you see | What to tell the user to run |
|---|---|
| Module or version errors, and `git -C <community> branch --show-current` ≠ `git -C <enterprise> branch --show-current` | Show both branches and **ask which version they want**, then: `<repo>/scripts/switch_version.py <version>` (refuses if a repo has local changes; let the user decide what to do with them) |
| `Outdated python version detected` / `Odoo requires Python >= …` (e.g. saas-19.x, 20.0 and master need 3.12) | `<python>` is too old for this Odoo version: install a Python it accepts and its dependencies as in Odoo's guide (https://www.odoo.com/documentation/20.0/administration/on_premise/source.html), then `<repo>/scripts/init.py` and give it that Python |
| "Playwright is not installed in …", Playwright version errors, `Executable doesn't exist`, missing host libraries, `<python>` not found, `config.toml` missing or with wrong paths | `<repo>/scripts/init.py` (re-runs setup, safe to repeat; installs Playwright + Chromium into `<python>` and checks Chromium starts; may ask for the sudo password) |
| `ModuleNotFoundError: <x>` from odoo-bin or in the log (common after switching version: `switch_version.py` does not update packages) | Odoo's Python dependencies for this version are missing: install them as in the Dependencies part of Odoo's guide (https://www.odoo.com/documentation/20.0/administration/on_premise/source.html). With Ubuntu's own python3: `cd <community> && sudo ./setup/debinstall.sh`. With a venv: `<python> -m pip install -r <community>/requirements.txt` |
| pip build error mentioning `pg_config`, `Python.h`, `lber.h`, `sasl.h` | `sudo apt install python3-dev build-essential libpq-dev libldap2-dev libsasl2-dev` (for a deadsnakes Python use `python3.X-dev`, `3.X` from `<python> --version`), then the same pip command again |
| `connection to server on socket ... failed` | `sudo systemctl start postgresql` |
| `psql: command not found` / `createdb: not found` | the PostgreSQL part of Odoo's guide: `sudo apt install postgresql postgresql-client && sudo -u postgres createuser -d -R -S $USER && createdb $USER` |
| `role "<name>" does not exist` | `sudo -u postgres createuser -d -R -S $USER && createdb $USER` (as in Odoo's guide) |
| `Port … is already in use` / `Address already in use` | change `port` in `config.toml` to a free one (e.g. 8090); you may edit it yourself if the user agrees |
| `ffmpeg: not found` | `sudo apt install ffmpeg` |
| `Permission denied` / read-only file system on the Odoo paths, `/var/run/postgresql` or `/tmp` | their sandboxed Claude wrapper blocks that path: tell them which path it must allow |
| anything else | quote the 2–3 key log lines and say what you think is missing |
