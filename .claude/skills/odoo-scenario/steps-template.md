# steps.md template

The user approves this file, and it holds what the flow is meant to do. Write it from the flow that passed the dry run, for a business reader. Always use this structure:

```markdown
# <title>

**Mode:** <demo|test> · **Modules:** <App name> (`technical_name`), …

## Users
| login | role |
|---|---|
| <login> | <person name, job, access level> |

## Seeded data
- <what setup.py creates, in business terms, with key values in bold>

## Steps
1. `[background]` <what setup.py does, one line>
2. `[on camera]` Intro caption: <the situation in one sentence>.
3. `[on camera]` <who> opens **<App → Menu → Submenu>**, clicks **<Button>** …

**<Optional group title, e.g. "Customer pays">**

4. `[on camera]` …

## Assumptions
- <each choice made for the user, marked "(your choice)" when they decided it>
- <external services: what is skipped or stubbed and what that means>

## Found while checking the flow
- <surprises from the session and dry runs that a real user would also hit, in plain words>

## Expected result
- <records, states and amounts that exist at the end>
```

Rules:
- One numbered step per user-visible action, as a concrete UI action. Bold the menus, buttons and field labels as they appear on screen.
  - ✗ "HR creates payslips"
  - ✓ "HR officer opens **Payroll → Pay Runs**, clicks **New**, picks the period, selects the 3 employees and clicks **Generate Payslips**"
- Several scenario.json steps can make one steps.md step (filling a whole form is one step).
- Tag every step `[background]` (setup.py, not filmed) or `[on camera]` (recorded).
- State the visible result of a step when it proves something ("The status moves to *Sales Order*").
- No selectors, no file paths, no code.
