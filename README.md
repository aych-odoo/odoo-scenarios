# odoo-scenarios

Describe an Odoo business scenario to Claude. Claude:

1. proposes concrete UI steps,
2. waits for your approval,
3. records a captioned video on a newly built database,
4. reports the frictions it hit.

## Setup (once, Ubuntu 22.04 or newer)
First install Odoo from source with Odoo's own guide: https://www.odoo.com/documentation/20.0/administration/on_premise/source.html
(Community and Enterprise sources, Python dependencies, PostgreSQL). Then:
```sh
python3 -c "$(curl -fsSL https://raw.githubusercontent.com/aych-odoo/odoo-scenarios/master/scripts/init.py)"
```
It puts the project in `~/odoo-scenarios`, finds your Odoo community and enterprise folders, and adds what the recorder needs on top of Odoo: ffmpeg, and Playwright + Chromium installed into the Python that runs your Odoo (`python3` from the guide, or your own venv's `python`). Safe to re-run.

Prefer another folder? Clone it anywhere and run that copy's setup instead: `git clone https://github.com/aych-odoo/odoo-scenarios.git <dir> && <dir>/scripts/init.py`. Everything works from any location; if you move the folder later, re-run `scripts/init.py` there (it rewrites the paths in `config.toml`).

## Use
See **[HELP.md](HELP.md)**: opening Claude, switching Odoo version, updating, finding videos.

Working on the project itself? **[FLOW.md](FLOW.md)** explains the technical flow: the runner's commands, how the databases are built and reused, and where every file is stored.
