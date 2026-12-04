# Undervisited Radar — Rank the Next Roblox Breakout

[![Undervisited Radar](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/c/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=undervisited-radar-20261204)

![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Biose-dot/undervisited-radar-20261204/rank.svg)
![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/Biose-dot/undervisited-radar-20261204/reward.svg)

A deterministic forecaster for the make.fun competition
"Undervisited Radar: Rank the Next Roblox Breakout". It reads one
snapshot of game records per test and ranks the games under 25,000
total visits that are most likely to pass 100,000 visits within the
30 days after the snapshot.

## How it works

For every snapshot in the input directory the program applies one
fixed, calibrated forecaster to each eligible game
(`visits < 25000`); games with no positive daily visits are skipped.
Let `dv` be the game's daily visits, `n` its length, and `pos` its
positive (> 0) days:

1. **Fading-spike rule.** If `n >= 8`, take `pre`, the positive
   values of `dv[:-3]`, and let `pmed` be its median. If the last
   three days `t = dv[-3:]` are strictly decreasing
   (`t[0] > t[1] > t[2]`) and every one of them is above
   `2.5 * pmed`, the spike is treated as already fading: the
   projected gain is simply `pmed * 30` (the young-age discount
   below still applies) and the game is done.
2. **Winsorize.** Otherwise compute `med`, the median of `pos`, and
   cap every daily value at `3.0 * med`, giving the winsorized
   series `cd`. This keeps one loud day from dominating the level
   or the trend.
3. **Level.** `level = 0.65 * (1-2-3 weighted mean of the last 3
   days of cd) + 0.35 * (mean of the last 7 days of cd)` — using
   all available days when the series is shorter than 7.
4. **Growth.** Fit a log-linear regression over the days of `cd`
   that are > 0 (x = day index, y = log(value)) and take
   `gr = exp(slope)` when there are at least 4 positive days,
   otherwise `gr = 1.05`. The factor is clamped to `[0.92, 1.15]`.
5. **Project 30 days.** Starting from `lv = level` and `gd = gr`,
   repeat 30 times: add `lv` to the gain, multiply `lv` by `gd`,
   then decay the growth toward flat with
   `gd = 1 + (gd - 1) * 0.97`.
6. **Young-age discount.** If the game has at most 5 positive
   days, its gain is multiplied by 0.4; otherwise, if it was
   released at most 10 days ago (`days_since_release <= 10`), its
   gain is multiplied by 0.7. Short, young histories are the least
   trustworthy signal in the data, so they are discounted hardest.
7. **Pick.** A game is a candidate when
   `total = visits + gains >= 105000`. Candidates are ordered by
   total descending (ties broken by game id ascending) and at most
   10 ids are emitted as `{"ranked": [...]}`. If nothing reaches
   105,000 the answer is an empty list, which is a valid answer.

Snapshots whose `daily_visits` series is shorter than 14 days —
as short as 7 — are handled by the same rules without error: the
last-7 mean simply uses the days that exist, and the fading-spike
rule only needs 8 days.

The program is pure Python 3.13 standard library, uses no network,
no randomness and no wall-clock state, and processes a full snapshot
in well under the 2-second per-test cap. Both grading runs therefore
write byte-identical output.

## Running it

The program processes **every** `*.in` file in the input directory
and writes the matching `*.out` file to the output directory:

```sh
python3 main.py
```

Directories come from the environment when set, matching the
competition harness:

- input: `$MAKEFUN_INPUT_DIR`, else `/input`
- output: `$MAKEFUN_OUTPUT_DIR`, else `/output`

Each input file is one JSON snapshot
`{"snapshot_date": "...", "games": [...]}`; each output file is one
JSON object `{"ranked": ["g123", ...]}` with at most 10 eligible
game ids, surest first (possibly empty).
