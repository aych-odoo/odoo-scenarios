# scenario.json and setup.py

Contents: setup.py · scenario.json keys · step fields · actions · selectors · example

## setup.py
Python run with `odoo-bin shell` (`env` is available; the runner commits). It runs on a fresh copy of the install snapshot before every session start/reset, dry run and recording.
- Dates relative to `fields.Date.today()`, never hard-coded.
- Create every user who logs in, with a password, and list them in `scenario.json` `users`.
- Realistic but fake names, emails and addresses.
- Only background data. What the user wants to see on camera is done in steps, not seeded.

## scenario.json keys
| Key | Value |
|---|---|
| `title` | short name of the flow |
| `request` | the user's words, verbatim |
| `mode` | `"demo"` (slow, for sales) or `"test"` (normal pace, for BA testing) |
| `status` | `"draft"`; `"approved"` only after the user approves `steps.md` |
| `created` | `"YYYY-MM-DD HH:MM"`, now; set once, never change it |
| `modules` | smallest list of technical module names to install |
| `start_as` | login used off camera before the first step (usually `"admin"`) |
| `users` | `{"<login>": {"password": "...", "role": "..."}}` |
| `steps` | list of steps (below) |

## Step fields
| Field | Use |
|---|---|
| `caption` | what the viewer reads during the step; consecutive steps with the same caption read as one action |
| `action` | one of the actions below |
| `target` | selector, or URL path for `goto` |
| `value` | text, key, login, seconds or Python, depending on the action |
| `pause` | optional: seconds to hold after the step (default: the mode's pace; dry runs and sessions ignore it) |
| `timeout` | optional: seconds to wait for a slow target (default 15 s for click/fill/select and 30 s for `wait` when recording; 8 s and 10 s in dry runs and sessions) |

## Actions
| Action | Fields |
|---|---|
| `goto` | `target`: URL path, e.g. `/odoo/action-sale.action_quotations_with_onboarding`, or an action's `path` such as `/odoo/sales` |
| `click` | `target`: selector |
| `fill` | `target`: input selector, `value`: text. For a many2one, follow with a `click` on `.o-autocomplete--dropdown-item:has-text('…')` |
| `select` | `target`: a native `<select>`, `value`: the option label |
| `press` | `value`: a key, e.g. `Enter` |
| `login` | `value`: a login from `users`. Shown on camera; the password comes from `users` |
| `wait` | `target`: selector that must become visible, or `value`: seconds |
| `server` | `value`: Python run in `odoo-bin shell` off camera, one JSON string (`\n` for line breaks). For crons and time passing; caption it, e.g. "One week later…" |
| `pause` | caption only (intro, outro) |

## Selectors
Playwright syntax: CSS plus `:has-text('…')`, `:text-is('…')`, `:has(…)`. Take them from this version's views, templates and tours, then confirm them in the session HTML.
- Tours use `:contains(x)`: write `:has-text('x')`.
- Prefer stable hooks: `button[name='action_confirm']`, `div[name='partner_id'] input`, `.o_list_button_add`, `.o_form_button_save`, menus `.o_app[data-menu-xmlid='…']` / `[data-menu-xmlid='…']`.
- When two widgets share a `name` (a stat button and a field), scope the selector (`.o_notebook div[name='…']`) or use the field's real name from the view.
- End the flow with a `wait` that proves the result, e.g. `.o_statusbar_status button[aria-checked='true']:has-text('Sales Order')`, so a dry run checks the outcome and not only the clicks.

## Example
```json
{
  "title": "Create and confirm a quotation",
  "request": "Show how a salesperson creates a quotation for an existing customer and confirms it.",
  "mode": "demo",
  "status": "draft",
  "created": "2026-11-25 06:31",
  "modules": ["sale_management"],
  "start_as": "admin",
  "users": {"admin": {"password": "admin"}, "sara": {"password": "sara", "role": "Salesperson"}},
  "steps": [
    {"caption": "Sara needs to quote 5 office chairs for Gemini Furniture.", "action": "pause", "pause": 3},
    {"caption": "Sara logs in", "action": "login", "value": "sara"},
    {"caption": "She opens the Sales app", "action": "click", "target": ".o_app[data-menu-xmlid='sale.sale_menu_root']"},
    {"caption": "and starts a new quotation", "action": "click", "target": "button.o_list_button_add"},
    {"caption": "She picks the customer", "action": "fill", "target": ".o_field_widget[name='partner_id'] input", "value": "Gemini"},
    {"caption": "She picks the customer", "action": "click", "target": ".o-autocomplete--dropdown-item:has-text('Gemini Furniture')"},
    {"caption": "She confirms the quotation", "action": "click", "target": ".o_statusbar_buttons button[name='action_confirm']"},
    {"caption": "It is now a sales order", "action": "wait", "target": ".o_statusbar_status button[aria-checked='true']:has-text('Sales Order')", "pause": 3}
  ]
}
```
