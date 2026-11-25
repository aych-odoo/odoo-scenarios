# odoo-scenarios: everyday commands

**Record a scenario.** Open Claude in the project folder with your sandboxed Claude command:

    cd ~/odoo-scenarios && bwrap-claude.sh

Then describe it in plain words, e.g. *"Record a demo where HR generates payslips for employees with attendance"*.
Claude checks the flow, shows you the steps, waits for your OK, then records.

**Change the Odoo version** (community and enterprise together):

    ~/odoo-scenarios/scripts/switch_version.py 20.0
    ~/odoo-scenarios/scripts/switch_version.py saas-19.3
    ~/odoo-scenarios/scripts/switch_version.py master

Switching does not change the Python packages. If Odoo then reports a missing package, install
that version's dependencies as in Odoo's guide: https://www.odoo.com/documentation/20.0/administration/on_premise/source.html

**Update / repair the setup** (safe to run any time):

    ~/odoo-scenarios/scripts/init.py

**Where are my videos?** `~/odoo-scenarios/scenarios/INDEX.md` lists every scenario, newest first.

**Settings** are in `~/odoo-scenarios/config.toml`. The scenario server uses port **8070**; change `port` there if it is busy.
`python` is the Python that runs Odoo and the recorder. To change it, re-run `init.py`: it installs Playwright there.

**Something broken?** Ask Claude for a dry run of any scenario. If your computer is missing something, it tells you what to install.

Your sandboxed Claude must be able to read your community/enterprise folders (and your own Python's folder, if `config.toml` points to one) and use `/var/run/postgresql` and `/tmp`.
