# Technical flow

How a scenario goes from a request to a video: what runs, which databases get created, and where every file
ends up. For using the project, see [README.md](README.md) and [HELP.md](HELP.md).

## The pieces

| Piece | Role |
|---|---|
| Claude + the `odoo-scenario` skill ([SKILL.md](.claude/skills/odoo-scenario/SKILL.md)) | Writes the scenario files, runs `./osc`, reads the results, asks the user for approval, writes the friction report. The skill is written for Claude, not for people (this file is the human version). `SKILL.md` holds the rules and the workflow; it loads `scenario-format.md`, `steps-template.md`, `frictions-template.md` and `troubleshooting.md` only when a step needs them. |
| [`./osc`](osc) | Shell wrapper: runs `src/osc.py` with the `python` from `config.toml` (the one that runs the user's Odoo, with Playwright installed into it). |
| [src/osc.py](src/osc.py) | The commands: `run`, `drop`, `index`, `session`. |
| [src/session.py](src/session.py) | `./osc session`: one Odoo server and one browser kept running in the background, to try steps one at a time while drafting. |
| [src/scenarios.py](src/scenarios.py) | Formats of `scenario.json` and `run.json` (TypedDicts), loading a scenario, writing `scenarios/INDEX.md`. |
| [src/databases.py](src/databases.py) | Postgres: install snapshots, run databases, seeding with `setup.py`. |
| [src/server.py](src/server.py) | Odoo: `odoo-bin` command lines, `odoo-bin shell`, a server running for the duration of a run. |
| [src/player.py](src/player.py) | Chromium via Playwright: logs in, plays the steps, records, converts the video to mp4. Also used by sessions. |
| [src/overlay.js](src/overlay.js) | Injected into every page: fake cursor, click rings, caption bar. |
| [src/settings.py](src/settings.py) | Values from `config.toml`, paths, screen size, pacing per mode. |
| [src/helpers.py](src/helpers.py) | Shared with `scripts/`: printing, running commands, reading `config.toml`. Standard library only. |
| [scripts/init.py](scripts/init.py) | One-time setup: finds the Odoo folders, installs ffmpeg and Playwright, writes `config.toml`. |
| [scripts/switch_version.py](scripts/switch_version.py) | Switches community and enterprise to the same branch. |

The Odoo sources (`community`, `enterprise` in `config.toml`) are only read, never modified.

## Files on disk

```
odoo-scenarios/
├── config.toml                  local paths + port (git-ignored, written by scripts/init.py)
├── scenarios/                   git-ignored, except example-quotation/ (the reference scenario)
│   ├── INDEX.md                 every scenario, newest first (generated after every run, drop and index)
│   └── <slug>/
│       ├── scenario.json        request, mode, status, modules, users, executable steps
│       ├── steps.md             plain-language steps the user approved (source of truth for intent)
│       ├── setup.py             background data, run in `odoo-bin shell`
│       └── runs/<version>_<YYYYMMDD-HHMM>/     one folder per recording, never for dry runs
│           ├── video.mp4
│           ├── run.json         per-step results (ok, timings, dialogs, notifications, console errors)
│           └── frictions.md     written by Claude after the recording
└── .odoo-data/                  git-ignored: Odoo's --data-dir for our databases only
    ├── filestore/<db>/          attachments of each database (copied and dropped together with it)
    ├── sessions/
    ├── addons/
    └── session/                 ./osc session: state.json, sock, session.log, odoo.log, NNN.png/.html
```

Each run also creates a temp folder, `/tmp/osc_<slug>_<random>/`, for everything technical. It stays out
of `scenarios/` so the scenario folder remains readable for non-technical users:

| File | When |
|---|---|
| `odoo.log` | always: the server output |
| `run.json` | dry runs (recordings write it into `runs/`) |
| `failure.png`, `failure.html` | a step failed: the page at that moment |
| `stop.png`, `stop.html` | `--stop-after N`: the page after step N |
| `raw/*.webm` | while recording; deleted once converted to `video.mp4` |

## Databases

Three kinds, all named `osc_*` (the runner never touches other databases):

| Database | Name | What it holds | Lifetime |
|---|---|---|---|
| Install snapshot | `osc_install_<modules hash>_<code hash>` | the scenario's modules installed on an empty database, no data | reused across runs and across scenarios with the same modules |
| Run database | `osc_<slug>` | a copy of the snapshot + the data from `setup.py` + whatever the steps did | recreated at every run; kept after the run for inspection |
| Session database | `osc_session_<slug>` | the same, for `./osc session` | recreated at every session start and reset; kept after stop |

### Why a snapshot

Installing modules takes minutes, copying a database takes seconds. The install result only depends on
the module list and the Odoo code, so it is built once and copied by every run, like a cache. Its name is
the cache key:

- **modules hash**: the sorted `modules` list. Scenarios with the same modules share one snapshot.
- **code hash**: `git rev-parse HEAD` + `git diff HEAD` + untracked files of both Odoo repos, plus the
  current ISO week. Any pull, branch switch or local edit changes the name, so a run never uses a snapshot
  built from older code. The week makes it rebuild weekly, well before the expiry date Odoo sets on a
  database at install.

### Building a snapshot (`install_snapshot()` in databases.py)

1. If `osc_install_<modules>_<code>` exists, use it.
2. Otherwise drop the other snapshots of the same modules (older code or week, or a `_building`
   leftover).
3. Install into `osc_install_<modules>_<code>_building` with `odoo-bin -i <modules> --stop-after-init`.
4. Rename it to the final name. An interrupted install only leaves a `_building` database, which is never
   used and is dropped by the next build.

### Names and Postgres' 63-byte limit

Postgres silently truncates longer names, and two names that only differ after byte 63 become the same
database. Snapshot names are always 29 bytes (38 while building). `osc_<slug>` would be too long for a slug
over 59 characters, so `db_name()` shortens such slugs to their first 50 characters + `_` + a hash.

## What one `./osc run <slug>` does

```
load scenario.json ─▶ port free? ─▶ install snapshot ─▶ copy to osc_<slug> ─▶ setup.py
                                    (build if missing)                          │
         run.json, video.mp4, INDEX.md ◀─ play steps in Chromium ◀─ Odoo server ┘
```

1. **Load** `scenarios/<slug>/scenario.json`. Without `--dry`, the scenario must have
   `"status": "approved"`, otherwise the run stops. `--dry` forces `test` pacing and no pauses.
2. **Check the port** from `config.toml` is free, so the browser can't talk to another Odoo by mistake.
3. **Get the install snapshot**: build it if missing (see above).
4. **Copy it** to `osc_<slug>` (`createdb -T`, plus its filestore folder), after dropping the previous
   `osc_<slug>`.
5. **Seed**: run `setup.py` followed by `QUIET_UI` (turns off tours and OdooBot) in `odoo-bin shell`, then
   commit. This happens on every run, dry or not, so the data is always today's and matches the current
   `setup.py`.
6. **Start Odoo** on `osc_<slug>`: `--http-port=<port> --db-filter=^osc_<slug>$ --max-cron-threads=0
   --data-dir=.odoo-data`, and wait (up to 2 minutes) until `/web/health` answers.
7. **Play in Chromium** (`play_in_browser()` in player.py):
   - log in as `start_as` in an unrecorded window and reuse its session, so the video starts logged in;
   - open the recorded window (1920×1080), inject `overlay.js`, and make `window.open` stay in the same
     tab (the video records a single tab);
   - for each step: show the caption, do the action, wait until Odoo is idle (no RPC in flight, no loading
     indicator), note the dialogs, notifications and console errors, then pause;
   - stop at the first failing step (saving `failure.png/.html`) or after step N with `--stop-after N`
     (saving `stop.png/.html`).
8. **Stop the server** and write `run.json`. A recording also gets `video.mp4` (ffmpeg converts
   Playwright's webm).
9. **Rewrite `scenarios/INDEX.md`**, even after a failure, so new drafts show up too.

Dry runs and recordings only differ in pacing, recording, the approval check and where `run.json` goes:

| | `--dry` | recording |
|---|---|---|
| needs `"status": "approved"` | no | yes |
| pace | `test` (fast), no pauses | the scenario's `mode` (`demo` is slow) |
| a missing target fails after | 8 s (10 s for a `wait`) | 15 s (30 s for a `wait`) |
| video | no | `runs/<version>_<date>/video.mp4` |
| `run.json` | temp folder | `runs/<version>_<date>/` |

## What `./osc session` does

A dry run starts from scratch every time, so trying one new selector costs about a minute. A session pays
that once:

```
./osc session start ─▶ background process: snapshot ─▶ copy to osc_session_<slug> ─▶ setup.py ─▶ Odoo + Chromium
                                                                                                  │
./osc session do / play / look / steps ──── Unix socket (.odoo-data/session/sock) ───────────────▶ │ one step at a time
```

- `start` launches `osc.py session _serve <slug>` as a detached process (its log is `session.log`) and
  returns once Odoo and the browser are ready, logged in as `start_as`. Starting again stops the previous
  session first: one session at a time.
- It uses its own port, **config port + 1** (`OSC_PORT`), and database, so `./osc run <slug> --dry` can run
  alongside it.
- Steps run with the same `Player` as recordings, at `test` pace with short timeouts (a missing target fails
  after 8 s). Each answer gives every step's result and a numbered screenshot + HTML (`NNN.png/.html`).
- `reset` stops the server, copies the snapshot again, re-runs `setup.py` and logs in again (about 25 s).
- The session stops by itself after an hour without commands.

## A scenario's life

1. **Draft**: Claude reads the Odoo code (manifests, views, tours, tests) and writes `scenario.json`
   (`"status": "draft"`) and `setup.py`.
2. **Session, then dry runs.** Claude builds the steps in `./osc session` (seconds per try, see below), then
   confirms them with `./osc run <slug> --dry` on a fresh database until every step passes. The first
   session or run builds the install snapshot (minutes). Editing steps or `setup.py` is cheap; changing
   `modules` means a new snapshot.
3. **Approval**: Claude writes `steps.md` from the passing flow and shows it. Once the user approves,
   `"status": "approved"`.
4. **Recording**: `./osc run <slug>` writes a new `runs/<version>_<date>/` folder.
5. **Frictions**: Claude writes `frictions.md` in that folder, from `run.json`, the video and what it had
   to work around during the dry runs.
6. **Changes later**: status back to `draft`, dry-run again, re-approve, record again. Old runs stay.

## Commands

```sh
./osc run  <slug> --dry                  # verify without recording
./osc run  <slug> --dry --stop-after N   # play steps 1..N, save a screenshot + the page HTML
./osc run  <slug>                        # record → scenarios/<slug>/runs/<version>_<date>/video.mp4
./osc run  <slug> --stop-after N         # record steps 1..N only (marked as partial in INDEX.md)
./osc drop <slug>                        # drop osc_<slug> and the snapshots of its modules
./osc index                              # rewrite scenarios/INDEX.md

./osc session start <slug>               # fresh osc_session_<slug> + setup.py, Odoo + Chromium stay open
./osc session do '<step JSON or list>'   # try steps in the live browser ('-' reads them from stdin)
./osc session play [N | N-M | N-]        # play steps of scenario.json as it is now
./osc session look                       # screenshot + HTML of the current page
./osc session steps                      # the steps that passed since start/reset, as JSON
./osc session reset                      # fresh database again (setup.py re-run)
./osc session stop
```

`drop` also removes the snapshot other scenarios with the same modules use; they rebuild it on their next
run. Snapshots of a module list that no scenario uses anymore (after a scenario's `modules` changed) are not
cleaned up automatically: drop them with `dropdb` and remove their `.odoo-data/filestore/<name>` folder.
