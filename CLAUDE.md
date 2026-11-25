# odoo-scenarios

Turns Odoo business scenarios into approved step lists, captioned videos and friction reports.

- Always follow the `odoo-scenario` skill (`.claude/skills/odoo-scenario/SKILL.md`) for any scenario request.
- Build and fix steps in a session (`./osc session`), then confirm with a dry run (`--dry`) on a fresh database: verify every step works *before* showing steps to the user.
- **Never record (run without `--dry`) a scenario whose steps the user has not approved** (`"status": "approved"` in `scenario.json`).
- "Continue / change / re-record scenario X" means: read `scenarios/X/` (scenario.json, steps.md, latest run) and carry on from there.
- Odoo sources: paths in `config.toml`. Read them, never modify them.
- Run the runner with `./osc ...`: it runs `src/osc.py` with the `python` from `config.toml` (the one that runs their Odoo).
- If the runner fails before the steps start for a machine reason (import error, Postgres, port, Odoo packages), follow the skill's `troubleshooting.md`. Never run sudo/apt/pip yourself; give the user the command.
