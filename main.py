#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads every snapshot ``<id>.in`` in the input directory (env
``MAKEFUN_INPUT_DIR`` or ``/input``) and writes ``<id>.out`` with
``{"ranked": [...]}`` to the output directory (env
``MAKEFUN_OUTPUT_DIR`` or ``/output``).

Calibrated forecaster (pure stdlib, deterministic):

* A game is eligible when ``visits < 25000``.
* Fading-spike rule: with at least 8 days of history, if the last
  three days are strictly decreasing and each is above 2.5x the
  median of the positive days before them, the projected gain is
  simply that pre-spike median times 30.
* Otherwise the daily series is winsorized at 3.0x the median of
  its positive days. The current level blends a 1-2-3 weighted
  mean of the last 3 winsorized days (65%) with the mean of the
  last 7 winsorized days (35%). Growth is the exponentiated slope
  of a log-linear regression over the positive winsorized days
  (default 1.05 when fewer than 4 positive days), clamped to
  [0.92, 1.15]. The next 30 days are summed with the growth
  factor decaying toward 1.0 by 0.97 per day.
* Young-age discount: games with at most 5 positive days keep
  only 40% of their projected gain; otherwise games released at
  most 10 days ago keep 70%.
* A game is a candidate when ``visits + gains >= 105000``.
  Candidates are ordered by total descending, ties by id
  ascending, and at most 10 ids are emitted.

Snapshots with fewer than 14 daily values (even as few as 7)
are handled without special cases beyond the rules above.
"""

import json
import math
import os
import sys

ELIGIBLE_MAX_VISITS = 25000
BREAKOUT_TOTAL = 105000
HORIZON_DAYS = 30
MAX_PICKS = 10

G_MIN = 0.92
G_MAX = 1.15
G_DEFAULT = 1.05
G_DECAY = 0.97


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def median(values):
    s = sorted(values)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2:
        return float(s[mid])
    return 0.5 * (s[mid - 1] + s[mid])


def young_age_cut(gains, positive_count, game):
    """Apply the young-age discount to a projected gain."""
    if positive_count <= 5:
        return gains * 0.4
    days_since_release = game.get("days_since_release")
    if days_since_release is not None and float(days_since_release) <= 10:
        return gains * 0.7
    return gains


def project_gains(game, dv):
    """Projected visits over the next 30 days for one game.

    Returns None when the game has no positive day (it is skipped).
    """
    n = len(dv)
    pos = [float(v) for v in dv if v > 0]
    if not pos:
        return None

    # Fading-spike rule.
    if n >= 8:
        pre = [float(v) for v in dv[:-3] if v > 0]
        if pre:
            pmed = median(pre)
            t = [float(v) for v in dv[-3:]]
            if t[0] > t[1] > t[2] and all(v > 2.5 * pmed for v in t):
                gains = pmed * 30.0
                return young_age_cut(gains, len(pos), game)

    # Winsorize at 3x the median of the positive days.
    med = median(pos)
    if med <= 0:
        return None
    cap = 3.0 * med
    cd = [min(float(v), cap) for v in dv]

    # Level: 65% weighted (1,2,3) mean of the last 3 days,
    # 35% mean of the last 7 days (all days when n < 7).
    last3 = cd[-3:]
    weights = [1.0, 2.0, 3.0][-len(last3):]
    wmean3 = sum(w * v for w, v in zip(weights, last3)) / sum(weights)
    last7 = cd[-7:]
    mean7 = sum(last7) / len(last7)
    level = 0.65 * wmean3 + 0.35 * mean7

    # Growth: log-linear regression over positive winsorized days,
    # x = day index, y = log(value).
    points = [(i, math.log(v)) for i, v in enumerate(cd) if v > 0]
    if len(points) >= 4:
        m = len(points)
        mean_x = sum(p[0] for p in points) / m
        mean_y = sum(p[1] for p in points) / m
        num = sum((x - mean_x) * (y - mean_y) for x, y in points)
        den = sum((x - mean_x) ** 2 for x, _ in points)
        slope = num / den if den > 0 else 0.0
        gr = math.exp(slope)
    else:
        gr = G_DEFAULT
    gr = clamp(gr, G_MIN, G_MAX)

    # Sum 30 days, decaying the growth factor toward 1.0.
    gains = 0.0
    lv = level
    gd = gr
    for _ in range(HORIZON_DAYS):
        gains += lv
        lv *= gd
        gd = 1.0 + (gd - 1.0) * G_DECAY

    return young_age_cut(gains, len(pos), game)


def rank_snapshot(games):
    scored = []
    for game in games:
        visits = int(game.get("visits", 0))
        if visits >= ELIGIBLE_MAX_VISITS:
            continue
        dv = game.get("daily_visits") or []
        gains = project_gains(game, dv)
        if gains is None:
            continue
        total = visits + gains
        if total >= BREAKOUT_TOTAL:
            scored.append((total, game["id"]))
    # Deterministic order: total desc, then id asc.
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [gid for _total, gid in scored[:MAX_PICKS]]


def solve_snapshot(data):
    games = data.get("games", []) if isinstance(data, dict) else []
    return rank_snapshot(games)


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        names = sorted(os.listdir(in_dir))
    except OSError:
        return 0
    os.makedirs(out_dir, exist_ok=True)
    for name in names:
        if not name.endswith(".in"):
            continue
        in_path = os.path.join(in_dir, name)
        if not os.path.isfile(in_path):
            continue
        try:
            with open(in_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            ranked = solve_snapshot(data)
        except Exception:
            ranked = []
        out_path = os.path.join(out_dir, name[:-3] + ".out")
        payload = json.dumps({"ranked": ranked}, separators=(",", ":"))
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
