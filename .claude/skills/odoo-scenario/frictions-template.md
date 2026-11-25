# frictions.md template

Written to `runs/<version>_<date>/frictions.md` after a recording, for product and BA readers. Always use this structure:

```markdown
# Frictions: <title> (Odoo <version>, <YYYY-MM-DD>)

<One line: all N steps passed / step X failed; whether there were error dialogs, console errors or warnings.>

## Blocker
- **Step <n> (<short place>): <what happened, one sentence>.** <What the user saw, with on-screen labels in bold.> *Why it hurts:* <the business consequence>. *Suggestion:* <a concrete product change>.

## Major
- …

## Minor
- …

## Worked well
- <what was smooth, so it is kept>
```

Rules:
- One bullet per friction, blockers first. Leave out empty severity sections.
- **Blocker:** the user can't finish the flow. **Major:** the user gets a wrong result, risks a business mistake, or needs help to continue. **Minor:** extra clicks, unclear labels, cosmetic issues.
- Start every bullet with its step number from `steps.md`, or "Setup" for something done off camera.
- Describe what is visible on screen, as a first-time user would see it, not the code behind it.
- Things worked around while building the flow ("Found while checking the flow") belong here too, marked with what the video does instead.
- Environment-only issues (no mail server, placeholder logo) go together in one minor bullet at the end.
