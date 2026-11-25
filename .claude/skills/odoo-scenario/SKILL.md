---
name: odoo-scenario
description: Turns an Odoo business scenario into a verified, user-approved step list, a captioned demo or test video recorded with Playwright, and a friction report. Use when the user describes an Odoo business flow to demo, test or record ("show how HR generates payslips", "record a video of a webshop order", a pasted scenario with company, products and steps), or asks to continue, change or re-record a scenario in scenarios/.
---

# Odoo scenario

Turn a scenario into `scenarios/<slug>/`, then into a video and a friction report. The runner is `./osc`. `config.toml` has the Odoo source paths (`community`, `enterprise`).

## Rules (apply for the whole task)
- **Odoo's source code is the only reference** for modules, menus, field and button names and selectors: this version's manifests, views, templates, tours and tests. Never use memory or earlier scenarios. Read the Odoo sources; never modify them.
- **Never show steps you have not run.** A flow is shown only after `./osc run <slug> --dry` passes every step on a fresh database.
- **Never record** (`./osc run <slug>` without `--dry`) unless the user approved this exact flow and `scenario.json` has `"status": "approved"`. Any change to the steps sets `"status": "draft"` and needs approval again.
- **Ask the user at once** when something only they can decide: the UI path differs from their description, a feature needs extra configuration, an extra business step is needed, the result differs from what they expect, or there are several reasonable ways. Describe what the screen shows, give the options, recommend one, then continue with their answer.
- **External services** (email, SMS, IAP, payment providers, bank sync, e-invoicing/EDI, any outside call): name the steps that need one and ask: skip, stub (Odoo's demo provider, for example) or keep and expect a failure. Never stub silently.
- **Machine failures** before any step plays (import error, Postgres, port, browser launch, "Odoo server did not start"): follow [troubleshooting.md](troubleshooting.md). A session's log is `.odoo-data/session/session.log`. Never run sudo, apt or pip.
- Keep `scenarios/<slug>/` readable for non-technical users. Screenshots, frames and logs go in temp folders.

## Scenario folder
| File | Content |
|---|---|
| `scenario.json` | request (verbatim), mode, status, modules, users, executable `steps` ([scenario-format.md](scenario-format.md)) |
| `setup.py` | background data, run with `odoo-bin shell` before every session, dry run and recording |
| `steps.md` | the plain-language flow the user approves ([steps-template.md](steps-template.md)) |
| `runs/<version>_<date>/` | `video.mp4`, `run.json`, `frictions.md` ([frictions-template.md](frictions-template.md)) |

`scenarios/example-quotation/` is a complete example. Copy its shape.

## Workflow
New scenario: start at step 1. Existing scenario ("continue / change / re-record X"): find it in `scenarios/INDEX.md` if the name is vague. Read its `scenario.json`, `steps.md` and latest `runs/*/run.json` and `frictions.md`; that is the whole context. Then go to step 4 (changes) or step 7 (re-record an approved flow).

```
- [ ] 1. Clarify
- [ ] 2. Read the Odoo code
- [ ] 3. Flag external services
- [ ] 4. Draft setup.py + scenario.json (status draft)
- [ ] 5. Build in a session, then dry-run: gate = every step passes on a fresh database
- [ ] 6. Write steps.md, show it: gate = explicit user approval → status approved
- [ ] 7. Record
- [ ] 8. Write frictions.md
- [ ] 9. Reply
```

### 1. Clarify
Ask in one batch, and only what changes the steps and isn't in the request: localization (country, currency, taxes), single or multi-company, which roles appear on camera, `mode` (`demo`: slow, for sales; `test`: normal pace, for BA testing). If the code (step 2) shows a decision coming (an external service, a setting), ask it in the same batch.

### 2. Read the Odoo code
For this version, find:
- **Modules:** each candidate's `__manifest__.py` and dependencies. Pick the smallest list.
- **Models:** fields, states, button methods.
- **Views:** menu paths (`menuitem` ids and parents), action `path`s, button `name`s and labels, field names.
- **Tours:** the best source of selectors and real flows: `grep -rl 'web_tour.tours' <community>/addons/<module> <enterprise>/<module> --include='*.js'`.
- **Python tests:** how to create valid records for `setup.py`.

### 3. Flag external services
See Rules. Ask before drafting the affected steps.

### 4. Draft
Write `setup.py` and `scenario.json` (`"status": "draft"`) following [scenario-format.md](scenario-format.md). A few steps are enough to start: step 5 grows the flow.

### 5. Build in a session, then dry-run
Build the flow in a session. A dry run restarts from scratch (about a minute per try); a session keeps Odoo and Chromium running (seconds per try).
```sh
./osc session start <slug>        # fresh osc_session_<slug> + setup.py, then Odoo and Chromium stay open
./osc session do - <<'EOF'        # try one step or a JSON list, same format as scenario.json
{"action": "click", "target": "button[name='action_confirm']"}
EOF
./osc session play 1-24           # play scenario.json as it is now: "5", "1-24", "30-", or nothing for all
./osc session look                # screenshot + HTML of the current page
./osc session steps               # steps that passed since start/reset, as JSON
./osc session reset               # fresh database (~25 s): after setup.py edits, or when tries left data behind
./osc session stop
```
Loop until the flow is complete:
1. Try the next step with `do`.
2. Read the answer: the step result, dialogs, notifications, console errors, and the screenshot and HTML paths. Read the screenshot. Grep the HTML for real `name`s and labels, together with the Odoo source.
3. If it failed, the browser is where it was: fix the step and retry only that step.
4. Put only the working step into `scenario.json`. Never write failed tries or detours.
5. If tries saved data that a fresh run won't have (an extra record, a confirmed order, a moved sequence number such as S00002), run `reset`, then `play 1-N`.

Then check on a fresh database: `./osc run <slug> --dry` (it can run while the session is open). **Done only when it passes every step.** If a step fails, its output gives the temp paths of `run.json`, `failure.png`, `failure.html` and `odoo.log`. Fix the step in the session, then dry-run again. Stop the session when done.

Timing facts:
- Changing `modules` triggers a module install (minutes) on the next start, reset or run. Anything else costs seconds.
- A missing target fails after 8 s in sessions and dry runs. Give a slow step its own `"timeout"`.
- `--stop-after N` plays steps 1 to N. Without `--dry` it records a partial video; do that only on request.
- Never create throwaway copies of a scenario to test something: use `do` and `play`.

Sort each problem:
- **Your mistake or a cosmetic difference** (selector, an extra confirmation dialog, a hidden column, scrolling): fix it. If a real user would trip on it too, note it for "Found while checking the flow".
- **The user's decision:** ask now (see Rules).

### 6. Approval
Write `steps.md` from the flow that passed, following [steps-template.md](steps-template.md). Show it in the chat, say the flow was checked end to end on a fresh database, and ask for approval. On changes: back to step 5, then show the updated steps. On explicit approval: set `"status": "approved"`.

### 7. Record
Run `./osc run <slug>`. If a step fails although the dry run passed: fix it, dry-run, tell the user what changed. If the meaning changed, get approval again. To rule out a stale install snapshot: `./osc drop <slug>`, then run again.

If an earlier run exists for the same Odoo version, compare the two `run.json` files and report what changed: failed steps, much slower steps, different dialogs or notifications.

### 8. Frictions
Write `runs/<run>/frictions.md` following [frictions-template.md](frictions-template.md). Judge as a first-time user who knows the business but not Odoo's code: what is visible on screen, not the selectors you know.

Sources:
- "Found while checking the flow" in `steps.md`.
- `run.json`: `error_dialogs`, `console_errors`, warning `notifications`, unexpected `dialogs`, slow `seconds`/`settle_seconds`, failed steps.
- Video frames, extracted to a temp folder: `ffmpeg -i video.mp4 -vf fps=0.5 <tmp>/%03d.png`. Look for hidden actions (cog menu, debug mode, settings first), unclear or inconsistent labels, non-obvious required fields or defaults, too many clicks, dead ends, confusing feedback.

### 9. Reply
- The absolute path of `video.mp4`.
- Whether every step passed.
- Blockers and majors from the frictions, with step numbers, and the path of `frictions.md`.
- "To change and re-record: tell me what to change in scenario `<slug>`."
