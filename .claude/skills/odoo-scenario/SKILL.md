---
name: odoo-scenario
description: Turn an Odoo business scenario into a verified, approved step list and a captioned demo / lambda-test video, plus a friction report. Use when the user describes a business flow to demo or test ("show how HR generates payslips", "record a video of ..."), or asks to continue, change or re-record an existing scenario in scenarios/.
---

# Odoo scenario → verified steps → approval → video → frictions

Paths come from `config.toml` (`community`, `enterprise`). Each scenario lives in `scenarios/<slug>/`:

| file | role |
|---|---|
| `scenario.json` | request (verbatim), mode, status, modules, users, executable `steps` |
| `steps.md` | plain-language steps shown to and approved by the user, the source of truth for intent |
| `setup.py` | background data, executed with `odoo-bin shell` (`env` is available; the runner commits) |
| `runs/<odoo-version>_<date>/` | `video.mp4`, `run.json`, `frictions.md` (nothing else, keep it readable for non-technical users) |

`scenarios/example-quotation/` (`scenario.json`, `steps.md`, `setup.py`, tracked in git) is a complete reference. Copy its shape.

**Core rule:** never show the user steps you have not run. Steps are drafted, then dry-run until they pass on a fresh DB, and only then shown for approval. Questions come up *during* the dry runs, so ask them then, not after approval.

## Continuing an existing scenario
If the user refers to an existing scenario but not by its exact slug ("the payroll one from yesterday"), find it in `scenarios/INDEX.md` (all scenarios, newest first). Then read `scenario.json`, `steps.md` and the latest `runs/*/run.json` and `frictions.md` first. That is the whole context; there is no need for the old chat. For any change to the steps: set `"status": "draft"`, change the flow, dry-run it until it passes (step 5), then show the updated `steps.md` and get approval again (step 6).

## 1. Clarify (only what changes the flow)
Ask only about things that would change the steps:
- Localization (payroll, accounting and tax flows are per-country).
- Single or multi-company.
- Which roles appear on camera.
- `mode`: `demo` (for sales, slow and polished) or `test` (for BA lambda testing, normal pace).

Skip any question the request already answers.

## 2. Analyze the code
Work out what the flow should look like in this version:
- **Modules:** the `__manifest__.py` of each candidate module, and its dependencies. Pick the minimal list to install.
- **Models:** fields, states and the button methods involved.
- **Views:** button labels and `name` attributes, and the menu path to each screen.
- **Existing tours:** these are the best source of selectors and real flows. Find them with `grep -rl 'web_tour.tours' <community>/addons/<mod> <enterprise>/<mod> --include='*.js'`.
- **Python tests:** they show how to create valid data for `setup.py`.

The code tells you what *should* happen. Only the dry run (step 5) tells you what *does* happen.

## 3. Flag external services
If the flow needs email, SMS, IAP (OCR/digitization), payment providers, bank sync, e-invoicing/EDI or any other external call, **tell the user which steps need it and ask how to proceed**: skip, stub, or keep the step and expect a failure. Never stub silently.

## 4. Draft the flow (`"status": "draft"`)
1. Write `setup.py`.
   - Use dates relative to `fields.Date.today()`, never hard-coded ones.
   - Create every user that will log in, with a password, and put those users in `scenario.json` `users`.
   - Use realistic but fake names.
2. Write `scenario.json`. Top-level keys: `title`, `request` (the user's words, verbatim), `mode` (`"demo"` or `"test"`), `status` (`"draft"`), `created` (`"YYYY-MM-DD HH:MM"`, now; set once, never change it), `modules`, `start_as` (login used off camera before recording starts), `users`, `steps`. Each step has `caption` (what the viewer reads), `action`, `target`, `value`, and an optional `pause` in seconds. Actions:
   - `goto`: `target` is a URL path, e.g. `/odoo/action-sale.action_quotations_with_onboarding`, or `/odoo/sales`.
   - `click`: `target` is a selector.
   - `fill`: `target` is an input selector, `value` is the text. For many2one fields, follow it with a `click` on `.o-autocomplete--dropdown-item:has-text("…")`.
   - `select`: a native `<select>`; `value` is the option label.
   - `press`: `value` is a key, e.g. `Enter`.
   - `login`: `value` is a login. Shown on camera; the password comes from `users`.
   - `wait`: `target` is a selector to wait for, or `value` is a number of seconds.
   - `server`: `value` is Python run in `odoo-bin shell` off camera, as a single JSON string (use `\n` for line breaks). Use it for crons and time passing; give it a caption like "One week later…".
   - `pause`: caption only (intro or outro).
3. **Selectors** use Playwright syntax, CSS plus `:has-text("…")`. Convert Odoo tour `:contains(x)` to `:has-text("x")`. Prefer stable hooks: `button[name=action_confirm]`, `div[name=partner_id] input`, `.o_list_button_add`, `.o_form_button_save`, and menu items `.o_app[data-menu-xmlid=…]` or `a:has-text("Pay Runs")`.
4. End the flow with a `wait` on something that proves the expected result, e.g. the status bar stage `.o_statusbar_status button[aria-checked='true']:has-text("…")`. That makes the dry run check the outcome, not only the clicks.

## 5. Dry-run until it works, asking as you go
Run `./osc run <slug> --dry`. It works on drafts, plays at full speed, records nothing and writes nothing into the scenario folder. The first dry run is slow (it installs the modules and runs `setup.py` into a seed snapshot); later ones take seconds. The snapshot rebuilds itself when `modules`, `setup.py` or the Odoo code change. When a step fails, the output prints the temp paths of `run.json`, `failure.png` and `odoo.log`; read them.

Errors in the module install or in `setup.py` are usually yours (wrong module name, missing dependency, bad field): fix them. If it fails before any step plays for a machine reason (import error, Postgres, port, browser launch, "Odoo server did not start"), read [troubleshooting.md](troubleshooting.md).

For each problem the dry run reveals:
- **Your mistake or a cosmetic difference** (wrong selector, an extra confirmation dialog, a column hidden by default, needing to scroll): fix it and keep going. Note it if a real user would trip on it too.
- **Something only the user can decide**: stop and ask right away. Describe what the screen shows, give the options, and say which one you recommend. Then continue with their answer. Examples:
  - the UI path differs from what the user described,
  - a feature or option is missing or needs extra configuration,
  - an extra business step is required,
  - the result differs from what the user expects,
  - there are several reasonable ways to do the same thing.

Done means a dry run passes every step. Recording (step 7) always installs from scratch, never from the snapshot.

## 6. Show the verified steps and get approval (hard stop)
Write `steps.md` from the flow that just passed. Number the steps. Write each one as a concrete UI action, not a vague business summary.
- ✗ "HR creates payslips"
- ✓ "HR officer opens **Payroll → Pay Runs**, clicks **New**, picks the period, selects the 3 employees and clicks **Generate Payslips**"

Tag every step:
- `[background]`: done by `setup.py`, not shown in the video.
- `[on camera]`: done in the UI and recorded.

Include these sections:
- **Users:** login and role of each user.
- **Seeded data:** what `setup.py` creates.
- **Assumptions:** including the user's answers from step 5.
- **Found while checking the flow:** surprises from the dry runs, in plain words. These become frictions later.
- **Expected result.**

Show it in the chat and say that the flow has already been checked end to end. **Do not record until the user explicitly approves.** If they ask for changes, change the flow, dry-run again (step 5), and show the updated steps. Once they approve, set `"status": "approved"`. The runner refuses to record anything that is not approved.

## 7. Record
Run `./osc run <slug>`. It always starts from a fresh DB and uses the scenario's mode pacing. Each run gets its own `runs/<version>_<timestamp>/` folder. If a step fails here even though the dry run passed, fix it and tell the user what changed. If the meaning changed, re-approve.

If an earlier run exists for the **same version**, compare the two `run.json` files and report what changed: failing steps, much slower steps, different dialogs or notifications. The code may have changed even though the version number did not.

## 8. Frictions → `runs/<run>/frictions.md`
Act as a first-time user who knows the business but not Odoo's code. Your knowledge of the code hides discoverability problems, so judge from what is visible on screen, not from the selectors you know.

Sources:
- The **Found while checking the flow** section of `steps.md`. Everything you had to work around during the dry runs.
- `run.json`: `error_dialogs`, `console_errors`, `notifications` (warnings), `dialogs` that appeared unexpectedly, `seconds` and `settle_seconds` (slow steps), and failed steps.
- A look at frames of the video for the points below. Extract the frames to a temp dir, not the scenario folder: `ffmpeg -i video.mp4 -vf fps=0.5 <tmp>/%03d.png`.
  - hidden actions (cog menu, debug mode, settings needed first),
  - unclear or inconsistent labels,
  - missing defaults or required fields that are not obvious,
  - too many clicks for the goal,
  - dead ends,
  - confusing feedback after an action.

Format: one bullet per friction with **severity** (blocker, major or minor), the step number, what happened, why it hurts the user, and a suggestion. Put blockers first.

## 9. Reply
- The absolute path of `video.mp4`.
- Whether every step passed.
- A friction summary, blockers and majors only, with step numbers, and the path to `frictions.md`.
- How to change and re-record: "tell me what to change in scenario `<slug>`".
