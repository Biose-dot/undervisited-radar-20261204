# Undervisited Radar — Rank the Next Roblox Breakout

[![Undervisited Radar](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=undervisited-radar-20261204)

![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Biose-dot/undervisited-radar-20261204/rank.svg)
![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Biose-dot/undervisited-radar-20261204/reward.svg)

A deterministic forecaster for the make.fun competition
"Undervisited Radar: Rank the Next Roblox Breakout". For each
snapshot it ranks the games under 25,000 total visits that are most
likely to reach 100,000 total visits within the 30 days after the
snapshot, surest first, at most 10 ids — or an empty list when it
expects no breakout at all.

## Approach

The forecaster was calibrated on the kit's twelve practice snapshots
and their known outcomes (quiet, normal, viral and no-breakout
weeks). For every eligible game (`visits < 25000`):

1. **Too-young cut.** Games with fewer than 4 observed (non-zero)
   days of history, or released fewer than 4 days ago, are never
   picked: their signal cannot be told apart from a one-day spike.
2. **Winsorized level.** Each daily value is capped at 3× the median
   positive day, so one huge day cannot dominate the measurements.
3. **SPK2 anti-spike rule.** If the biggest day of the last week is
   at least 2.5× the median of its neighbours and at least 40% of
   the week's total, it is an isolated spike and is replaced by the
   neighbours' median before anything is measured.
4. **Level and growth.** The level is a recency-weighted mean of the
   last five cleaned days (weights 0.08/0.12/0.17/0.26/0.37). The
   growth factor is the per-day ratio between equal recent and prior
   windows of the cleaned history, clamped to [0.90, 1.15].
5. **Decaying projection.** The next 30 days are summed day by day;
   the growth premium decays geometrically each day (factor 0.950,
   up to 0.975 for games whose favorites share and average session
   length show staying power).
6. **Pick threshold.** A game is picked when its projected total
   reaches 105,000 — the 100,000 breakout line plus a margin for
   day-to-day noise. Picks are ordered by projected total, strongest
   first, with the game id as a stable tie-break.

## Running it

```sh
python3 main.py
```

The program reads every `<id>.in` snapshot in `/input` and writes
the matching `<id>.out` in `/output`. Each input is one JSON object
`{"snapshot_date": "...", "games": [...]}`; each output is one JSON
object `{"ranked": ["g123", ...]}` (possibly empty). Python 3
standard library only, no network, no randomness and no clock, so
repeated runs write byte-identical answers, and a full snapshot is
processed in well under the 2-second per-test cap.
