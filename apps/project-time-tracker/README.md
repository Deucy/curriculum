# Time Budget

A project and task time tracker built around one question: **am I about to fall behind?**

Most trackers only tell you where the time *went*. This one asks you, up front, how much
time each project and task should be allowed, then measures the real time against that
budget and warns you while there is still room to react.

Open `index.html` in a browser. There is no build step, no install, and no server —
it is plain HTML, CSS and JavaScript, and your data stays in that browser.

## What it does

**Budgets, set at both levels**
- Every project gets an hour budget and a due date.
- Every task gets its own "time to allow" and its own due date.
- A project with no budget of its own totals up its task estimates, so a plan built
  bottom-up still gets a budget bar.

**Time tracked two ways**
- A live timer you start and stop from any task row. It survives a page reload, shows
  in the browser tab title, and stopping one task's timer to start another's is one click.
- Manual entry with **+ time**, for the work you did before you thought to hit start.
- A run under five seconds is discarded rather than logged — a misclick is noise, not data.

**The part that stops you falling behind**
- **Pace needed** — the headline number. Remaining budget divided by the *workdays*
  left before the due date, so you see "needs 4.4h/day for 8 workdays" rather than a
  bar that quietly fills up. Weekends are excluded, because a budget spread across
  days nobody works flatters the plan.
- **Needs attention** on the dashboard collects everything urgent, worst first: overdue
  tasks, tasks past their estimate, work due within two days, and projects whose
  remaining hours no longer fit the days left.
- A count of those items sits on the Dashboard nav item, so it is visible from any screen.
- Progress bars turn amber at 80% of budget and red past 100%, per task and per project.

**Housekeeping**
- Complete, edit, or delete tasks; archive or delete projects. Deleting cleans up the
  time logged against it rather than leaving orphans.
- The **Time log** view groups every entry by day with daily totals, and entries can be
  edited or deleted after the fact.
- **Export data** writes a JSON file; **Import data** reads it back. That is the backup
  story, and how you move between browsers or machines.

## Files

| File | Purpose |
| --- | --- |
| `index.html` | Page shell — sidebar, view container, dialog, toast |
| `styles.css` | All styling, including the dark theme |
| `app.js` | Data model, budget/pace maths, views, and event handling |
| `test/e2e.js` | Browser tests — see below |

## Running the tests

33 end-to-end checks drive a real browser through the whole app: sample data, timers,
manual entry, project and task creation, completion, deletion, cross-reload persistence,
and mobile layout.

```bash
npm install playwright        # if it is not already available
node test/e2e.js
```

It exits non-zero if any check fails or the page logs a JavaScript error.

## Notes and limits

- **Storage is per browser.** Data lives in `localStorage`, so it does not sync between
  machines or people, and clearing site data clears it. Use Export for backups.
- **Single user.** There are no accounts and no server, so this tracks *your* time.
  Sharing a team's time would need a backend, which this deliberately does not have.
- Open in two tabs and they stay in step — a change in one re-renders the other.
