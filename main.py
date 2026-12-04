#!/usr/bin/env python3
"""Undervisited Radar — rank small Roblox games by projected breakout.

For every snapshot file ``<id>.in`` found in the input directory this
program looks at the games inside it, keeps only the genuinely
under-visited ones (fewer than 25,000 lifetime visits), projects how
many visits each of them is likely to gain over the next 30 days, and
writes the ids of the strongest candidates to ``<id>.out`` as JSON of
the form ``{"ranked": [...]}``.

Design notes:

* Standard library only, fully deterministic: the same snapshot always
  produces the same shortlist.
* A snapshot that cannot be read or parsed never aborts the run — it
  simply yields an empty ranking for that file.
* The process always exits with status 0.
"""

import json
import math
import os
import sys

# --- Tunables fixed by the competition spec -------------------------------

VISIT_CEILING = 25000        # only games below this many visits qualify
TARGET_TOTAL = 105000        # visits + projected gains must reach this
MAX_RANKED = 10              # the shortlist never holds more ids than this
PROJECTION_DAYS = 30         # gains are projected this many days ahead

INPUT_DIR = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
OUTPUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")


# --- Small numeric helpers -------------------------------------------------

def median(values):
    """Median of a non-empty sequence of numbers.

    The middle value of the sorted sequence; when the count is even,
    the mean of the two middle values.
    """
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _young_discount(gains, positive_days, days_since_release):
    """Step 5 of the projection: shrink gains for very young games.

    A game with at most five positive days has barely any track record,
    so its projection is cut to 40%. Otherwise, a game released ten or
    fewer days ago still gets a milder 30% cut. The two discounts never
    stack — the first matching rule wins.
    """
    if positive_days <= 5:
        return gains * 0.4
    if days_since_release is not None and days_since_release <= 10:
        return gains * 0.7
    return gains


def _log_linear_growth(capped):
    """Daily growth factor from a log-linear fit over the positive days.

    Points are (day index, log(value)) for every positive entry of the
    capped series. With at least four points the factor is exp(slope)
    of the least-squares line; with fewer points a neutral 1.05 is
    assumed. The factor is clamped to [0.92, 1.15] either way.
    """
    points = [(i, math.log(v)) for i, v in enumerate(capped) if v > 0]
    if len(points) < 4:
        return 1.05
    n = len(points)
    mean_x = sum(p[0] for p in points) / n
    mean_y = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mean_x) ** 2 for p in points)
    if sxx == 0:
        return 1.05
    sxy = sum((p[0] - mean_x) * (p[1] - mean_y) for p in points)
    growth = math.exp(sxy / sxx)
    return max(0.92, min(1.15, growth))


def gains(game, dv):
    """Project the visits a game will gain over the next 30 days.

    ``dv`` is the game's daily-visits series. Returns ``None`` when the
    series has no positive day at all, because then there is no signal
    to project from.
    """
    positive = [v for v in dv if v > 0]
    if not positive:
        return None
    days_since_release = game.get("days_since_release")

    # Step 1 — fading spike: the last three days collapse from a level
    # far above the earlier median, so the spike is already over. The
    # honest projection is the earlier median, repeated for 30 days.
    if len(dv) >= 8:
        pre = [v for v in dv[:-3] if v > 0]
        if pre:
            pmed = median(pre)
            tail = dv[-3:]
            strictly_falling = tail[0] > tail[1] > tail[2]
            if strictly_falling and all(v > 2.5 * pmed for v in tail):
                raw = pmed * PROJECTION_DAYS
                return _young_discount(raw, len(positive),
                                       days_since_release)

    # Step 2 — winsorize: cap every day at three times the median of
    # the positive days, so one freak day cannot dominate the estimate.
    med = median(positive)
    if med <= 0:
        return None
    cap = 3.0 * med
    capped = [min(v, cap) for v in dv]

    # Step 3 — level: blend a recency-weighted mean of the last three
    # days (weights 1, 2, 3, right-aligned when fewer days exist) with
    # the plain mean of the last seven days.
    k = min(3, len(capped))
    weights = list(range(4 - k, 4))
    wmean3 = (sum(w * v for w, v in zip(weights, capped[-k:]))
              / sum(weights))
    last7 = capped[-7:]
    mean7 = sum(last7) / len(last7)
    level = 0.65 * wmean3 + 0.35 * mean7

    # Step 4 — accumulate 30 days of growth, letting the growth factor
    # itself decay toward 1.0 by 3% per day so trends fade gently.
    growth = _log_linear_growth(capped)
    total = 0.0
    lv = level
    gd = growth
    for _ in range(PROJECTION_DAYS):
        total += lv
        lv *= gd
        gd = 1.0 + (gd - 1.0) * 0.97

    # Step 5 — discount the projection for very young games.
    return _young_discount(total, len(positive), days_since_release)


def rank_games(snapshot):
    """Return the shortlist of game ids for one parsed snapshot.

    Only games under the visit ceiling are eligible. A game becomes a
    candidate when its current visits plus its projected gains reach
    the target total. Candidates are ordered by that total, highest
    first; ties go to the smaller id. At most MAX_RANKED ids survive.
    """
    if not isinstance(snapshot, dict):
        return []
    games = snapshot.get("games")
    if not isinstance(games, list):
        return []
    scored = []
    for game in games:
        if not isinstance(game, dict):
            continue
        visits = game.get("visits")
        dv = game.get("daily_visits")
        if visits is None or not isinstance(dv, list):
            continue
        if visits >= VISIT_CEILING:
            continue
        projected = gains(game, dv)
        if projected is None:
            continue
        total = visits + projected
        if total >= TARGET_TOTAL:
            scored.append((total, game.get("id")))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [game_id for _, game_id in scored[:MAX_RANKED]]


def process_file(in_path, out_path):
    """Rank one snapshot file and write its ``.out`` counterpart.

    Any read or parse failure produces an empty ranking instead of an
    error, so a single bad snapshot cannot spoil the whole batch.
    """
    ranked = []
    try:
        with open(in_path, "r", encoding="utf-8") as fh:
            snapshot = json.load(fh)
        ranked = rank_games(snapshot)
    except Exception:
        ranked = []
    try:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump({"ranked": ranked}, fh)
            fh.write("\n")
    except Exception:
        pass


def main():
    """Process every ``<id>.in`` in the input dir; always exit 0."""
    try:
        os.makedirs(OUTPUT_DIR, exist_ok=True)
    except Exception:
        pass
    try:
        names = sorted(os.listdir(INPUT_DIR))
    except Exception:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        stem = name[:-len(".in")]
        process_file(os.path.join(INPUT_DIR, name),
                     os.path.join(OUTPUT_DIR, stem + ".out"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
