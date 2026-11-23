# Project dashboard

A local page showing progress, days left, the plan checklist, recent decisions and work, the diagrams, the ground-truth cases, and a Present mode for advisors. Everything is read live from the repo files, so there's nothing to update by hand: edit `docs/plan.md` (or any other source file) and an open page catches up within 30 seconds.

## Run it

On the server:

```bash
python dashboard/serve.py            # http://localhost:8765, Ctrl+C to stop
```

If 8765 is taken (another user on the server has it), the server moves to the next free port. Use whatever port it prints in the `ssh -L` command below.

On your Mac:

```bash
ssh -L 8765:localhost:8765 <server>   # VS Code Remote forwards the port for you
```

Then open http://localhost:8765. Press **P** (or the Present button) for the advisor view, and **Esc** to leave it. Bookmark `http://localhost:8765/#present` to open straight into Present mode.

`serve.py` serves only an allowlist (`dashboard/*.html|svg`, `docs/*.md|pdf`, `results/figures/*.svg|png`, `results/dev_cases.md`, `ground_truth/cases.md`, `ground_truth/graphs/cases.csv`). Don't swap it for `python -m http.server`: other users on the server can reach localhost ports, and that would expose the whole repo, including the database.

## Where each part comes from

| Section | Source | Conventions it relies on |
|---|---|---|
| Countdowns | `Deadlines:` line in `docs/plan.md` | `… due **Dec 1, 2026**`, optional ` at 17:00` inside the bold |
| Progress bar, timeline, checklist | `docs/plan.md` | `## Week N — Mon D–D: Title` headings; `- [ ]` / `- [x]` items; a heading containing "Stretch" is left out of the overall % |
| Waiting on me | `docs/plan.md` | open items that start with `User` or `Revisit` |
| Recent decisions / work | `docs/decisions.md`, `docs/methodology.md` | one `- ` bullet per entry, newest at the bottom |
| Diagrams | `results/figures/*.svg` (PNG if no SVG) | regenerate with `python scripts/make_figures.py`; tagged "possibly stale" when `schema.py`, `architecture.md` or `make_figures.py` changed after the figure was made |
| Ground truth | `ground_truth/cases.md` "Summary table" + "Evaluation split" line, and `results/dev_cases.md` | |
| Present mode pitch | `docs/overview.md` | |
| Tor analogy | `dashboard/tor_analogy.svg` | hand-edited; colors come from the page's `ta-*` CSS classes |
