# Round 58 research: the shape of the week

Date: 2026-12-14

## Sources

1. UI Patterns, **Streak Counter**. Show the pattern, not only the number:
   a count beside the days it stands for, near the action that keeps it.
   <https://ui-patterns.com/patterns/StreakCounter>
2. Sitka Design System, **Goal & Streak**. A weekly goal bar with the met
   state and the current run; the words carry the state.
   <https://jsrothwell.github.io/Sitka/patterns/goal-streak>
3. Supercell, **Brawl Stars daily streaks**. A missed day resets the run, so
   the week must show the miss instead of hiding it.
   <https://support.supercell.com/brawl-stars/en/articles/daily-streaks.html>

## Three ideas

1. **Goal week strip.** Seven flat cells for the last seven saved days:
   filled when the day met the goal, hollow when under, empty for a gap. The
   `N of 7` word carries the count. **Shipped in 0.5.52.**
2. **Best week.** Name the best seven-day run in the saved history. Not
   built: the streak and the strip already answer the recent form.
3. **Goal change mark.** A small mark on the day the goal changed, so a
   missed day at a lower goal is not read as a failure. Not built: the saved
   days do not carry the goal of that day.

## What shipped

- `goal_week` keeps the last seven rows and names met, under and gap.
- Home draws the strip in flat cells and the count in words. The strip folds
  under 420 px with the bar.
- Unit tests cover met, under, gap, seven-day trim and the off goal. The
  window test covers the strip, the fold and the saved goal.
