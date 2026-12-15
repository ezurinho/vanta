"""Flat chart of the worst and typical session score for each playstyle.

The chart reads the same rows as the comparison table. A style with no
scored session gets a gap, because a zero-length bar would claim a measured
zero. No script, no images, no gradients.
"""
import os
from html import escape

TRACK_PX = 600
BAR_HEIGHT = 20
STRONG_MIN = 70
WEAK_MAX = 40
FLOOR_DEPTH = 3
# The recent-form block reads the last five sessions, gaps included.
RECENT_DEPTH = 5
PEAK_DEPTH = 3
# One point per session is the smallest slope worth a direction label.
TREND_FLAT = 1.0


def geometry(score, track=TRACK_PX):
    """Bar width in pixels for one worst-session score, or None."""
    if score is None or score == "":
        return None
    value = max(0.0, min(100.0, float(score)))
    return {
        "track": track,
        "width": int(round(track * value / 100.0)),
        "score": value,
    }


def best_session(rows):
    """Style and score of the highest scored session, or None."""
    scored = []
    for row in rows:
        if len(row) < 4:
            continue
        name = str(row[0])
        values = [float(score) for score in row[3]
                  if score is not None and score != ""]
        if values:
            scored.append((name, max(values)))
    return max(scored, key=lambda item: (item[1], item[0])) if scored else None


def score_buckets(scores):
    """Count scored sessions in low, middle and strong buckets."""
    values = [float(score) for score in scores
              if score is not None and score != ""]
    return {
        "low": sum(1 for value in values if value < 40),
        "mid": sum(1 for value in values if 40 <= value < STRONG_MIN),
        "high": sum(1 for value in values if value >= STRONG_MIN),
        "total": len(values),
    }


def distribution(rows):
    """Bucket counts for every style that has a scored session."""
    result = []
    for row in rows:
        if len(row) < 4:
            continue
        buckets = score_buckets(row[3])
        if buckets["total"]:
            result.append((str(row[0]), buckets))
    return result


def most_consistent(rows):
    """Style with the smallest best-to-worst spread, or None."""
    scored = []
    for row in rows:
        if len(row) < 4:
            continue
        value = spread(row[3])
        if value is not None:
            scored.append((str(row[0]), value))
    return min(scored, key=lambda item: item[1]) if scored else None


def _tone(score):
    if score >= 70:
        return "good"
    if score >= 40:
        return "mid"
    return "bad"


def floor_score(scores, depth=FLOOR_DEPTH):
    """Mean of the lowest scored sessions, or None without a score.

    The style with many weak runs cannot hide behind one good run. A style
    with fewer than `depth` runs uses the runs it has and reports the count.
    """
    values = [float(score) for score in scores
              if score is not None and score != ""]
    if not values:
        return None
    used = sorted(values)[:max(1, int(depth))]
    return {
        "score": round(sum(used) / len(used), 1),
        "used": len(used),
        "total": len(values),
    }


def best_peak(rows):
    """Style with the highest peak window, or None when no style has one."""
    scored = []
    for row in rows:
        if len(row) < 4:
            continue
        data = peak_window(row[3])
        if data is not None:
            scored.append((str(row[0]), data["mean"]))
    if not scored:
        return None
    return max(scored, key=lambda item: (item[1], item[0]))


def best_floor(rows):
    """Style with the highest three-run floor, or None."""
    scored = []
    for row in rows:
        if len(row) < 4:
            continue
        data = floor_score(row[3])
        if data is not None:
            scored.append((str(row[0]), data["score"]))
    return max(scored, key=lambda item: (item[1], item[0])) if scored else None


def peak_window(scores, depth=PEAK_DEPTH):
    """Best mean of three scored sessions in a row, and the latest three.

    A run needs three consecutive saved sessions with a score. A gap breaks
    the run: a missing score is not a zero. The latest window is compared to
    the peak, so a style can hold a strong median and still sit below it.
    """
    values = [None if score is None or score == "" else round(float(score), 1)
              for score in scores]
    scored = [(index, value) for index, value in enumerate(values)
              if value is not None]
    if len(scored) < depth:
        return None
    best = None
    for start in range(len(scored) - depth + 1):
        chunk = scored[start:start + depth]
        if chunk[-1][0] - chunk[0][0] != depth - 1:
            continue
        mean = round(sum(value for _index, value in chunk) / depth, 1)
        if best is None or mean > best["mean"]:
            best = {"mean": mean, "window": [value for _index, value in chunk],
                    "from": chunk[0][0] + 1, "to": chunk[-1][0] + 1}
    if best is None:
        return None
    latest = values[-depth:]
    if len(latest) == depth and all(value is not None for value in latest):
        current = round(sum(latest) / depth, 1)
    else:
        current = None
    best["current"] = current
    best["delta"] = None if current is None else round(current - best["mean"], 1)
    best["sessions"] = len(values)
    return best


def strong_streak(scores, minimum=STRONG_MIN):
    """Longest and current run of sessions at or above the strong mark.

    A run needs consecutive saved sessions at the mark. A gap breaks the run:
    a missing score is not a zero and it is not a strong session. The current
    run counts back from the newest session, so a weak last session or a last
    session with no score means there is no run now.
    """
    values = [None if score is None or score == "" else round(float(score), 1)
              for score in scores]
    if not any(value is not None for value in values):
        return None
    runs = []
    start = None
    for index, value in enumerate(values):
        strong = value is not None and value >= minimum
        if strong and start is None:
            start = index
        elif not strong and start is not None:
            runs.append((start, index - 1))
            start = None
    if start is not None:
        runs.append((start, len(values) - 1))
    last = values[-1]
    last_state = "gap" if last is None else (
        "strong" if last >= minimum else "weak")
    if not runs:
        return {"longest": 0, "current": 0, "from": None, "to": None,
                "sessions": len(values), "minimum": minimum, "strong": 0,
                "last": last_state}
    longest = max(runs, key=lambda run: (run[1] - run[0] + 1, -run[0]))
    current = 0
    if runs[-1][1] == len(values) - 1:
        current = runs[-1][1] - runs[-1][0] + 1
    return {
        "longest": longest[1] - longest[0] + 1,
        "current": current,
        "from": longest[0] + 1,
        "to": longest[1] + 1,
        "sessions": len(values),
        "minimum": minimum,
        "strong": sum(run[1] - run[0] + 1 for run in runs),
        "last": last_state,
    }


def summary(rows):
    """Count the scored styles and find the lowest worst-session score."""
    scored = [(str(row[0]), float(row[1])) for row in rows
              if row[1] is not None and row[1] != ""]
    lowest = min(scored, key=lambda item: item[1]) if scored else None
    return {"styles": len(rows), "scored": len(scored), "lowest": lowest,
            "consistent": most_consistent(rows), "best": best_session(rows),
            "floor": best_floor(rows), "steepest": best_trend(rows),
            "peak": best_peak(rows)}


def strong_rate(scores, minimum=STRONG_MIN):
    """Share of scored sessions at or above the strong threshold, 0-100."""
    values = [float(score) for score in scores
              if score is not None and score != ""]
    if not values:
        return None
    strong = sum(1 for score in values if score >= minimum)
    return round(100.0 * strong / len(values), 1)


def retention(scores):
    """Compare the strong-session rate in the older and newer halves."""
    values = [float(score) for score in scores
              if score is not None and score != ""]
    if len(values) < 2:
        return None
    middle = len(values) // 2
    older = strong_rate(values[:middle])
    newer = strong_rate(values[middle:])
    return {
        "older": older,
        "newer": newer,
        "delta": newer - older,
        "sessions": len(values),
        "threshold": STRONG_MIN,
    }


def spread(scores):
    """Distance between the best and worst scored session, 0-100."""
    values = [float(score) for score in scores
              if score is not None and score != ""]
    if len(values) < 2:
        return None
    return round(max(values) - min(values), 1)


def session_range(scores):
    """Worst, median and best scored session on one 0-100 scale."""
    values = sorted(float(score) for score in scores
                    if score is not None and score != "")
    if not values:
        return None
    return {
        "low": round(values[0], 1),
        "median": median_score(values),
        "high": round(values[-1], 1),
        "sessions": len(values),
    }


def recent_form(scores, depth=RECENT_DEPTH):
    """The last few sessions, their mean and the move against the median.

    The window keeps the session order and a gap stays a gap: the mean uses
    the scored sessions in the window and names how many are missing. A
    missing score is never a zero.
    """
    values = [None if score is None or score == "" else round(float(score), 1)
              for score in scores]
    if not any(value is not None for value in values):
        return None
    window = values[-depth:]
    scored = [value for value in window if value is not None]
    median = median_score(values)
    if not scored:
        return {"window": window, "scored": [], "mean": None,
                "median": median, "delta": None, "direction": "none",
                "sessions": len(values), "gaps": len(window)}
    mean = round(sum(scored) / len(scored), 1)
    delta = None if median is None else round(mean - median, 1)
    if delta is None:
        direction = "none"
    elif delta >= 1:
        direction = "up"
    elif delta <= -1:
        direction = "down"
    else:
        direction = "level"
    return {"window": window, "scored": scored, "mean": mean,
            "median": median, "delta": delta, "direction": direction,
            "sessions": len(values), "gaps": sum(1 for value in window
                                                 if value is None)}


def coverage(rows):
    """Scored and total sessions for each style, in row order.

    A session with no score is a gap, not a zero. A style with no session is
    left out; the report state still counts the style.
    """
    result = []
    for row in rows:
        if len(row) > 3:
            scores = row[3]
        elif row[1] is not None and row[1] != "":
            scores = [row[1]]
        else:
            scores = []
        total = len(scores)
        if not total:
            continue
        scored = sum(1 for score in scores
                     if score is not None and score != "")
        result.append((str(row[0]), scored, total, total - scored))
    return result


CONSISTENCY_BAND = 10


def consistency(scores, band=CONSISTENCY_BAND):
    """Share of scored sessions close to the style median.

    A band of 10 points around the median says how repeatable a style is. One
    bad run moves the median less than the mean, so the count is not pulled by
    an outlier. A session with no score is a gap and stays out of both counts.
    """
    values = [round(float(score), 1) for score in scores
              if score is not None and score != ""]
    if not values:
        return None
    center = median_score(values)
    inside = sum(1 for value in values if abs(value - center) <= band)
    return {
        "band": band,
        "median": center,
        "inside": inside,
        "scored": len(values),
        "pct": round(100.0 * inside / len(values), 1),
    }


def report_status(rows):
    """One visible state: ready, partial data, or no data.

    `sessions` stays the scored count for existing callers. `total_sessions`
    includes a session with no score, so partial data is visible and honest.
    """
    data = coverage(rows)
    scored = sum(item[1] for item in data)
    total = sum(item[2] for item in data)
    if not scored:
        state = "empty"
    elif scored < total:
        state = "partial"
    else:
        state = "ready"
    return {
        "ready": bool(scored),
        "styles": len(rows),
        "sessions": scored,
        "scored": scored,
        "total_sessions": total,
        "gaps": total - scored,
        "coverage": round(100.0 * scored / total, 1) if total else 0.0,
        "state": state,
    }


def median_score(scores):
    """Middle scored session, 0-100, or None without a score.

    An even count uses the mean of the two middle scores. One bad session
    moves this value less than the worst-session bar.
    """
    values = sorted(float(score) for score in scores
                    if score is not None and score != "")
    if not values:
        return None
    middle = len(values) // 2
    if len(values) % 2:
        return round(values[middle], 1)
    return round((values[middle - 1] + values[middle]) / 2.0, 1)


def trend_direction(slope):
    """Name a slope in points per session without using colour alone."""
    if slope >= TREND_FLAT:
        return "rising"
    if slope <= -TREND_FLAT:
        return "falling"
    return "flat"


def session_slope(scores):
    """Least-squares slope over the scored sessions, in points per session.

    The x value is the session position in log order, so an unscored session
    keeps its place and does not compress the line. A style needs two scored
    sessions; one session has no slope, and a gap is never a zero.
    """
    points = []
    for index, score in enumerate(scores, 1):
        if score is None or score == "":
            continue
        points.append((float(index), float(score)))
    if len(points) < 2:
        return None
    count = len(points)
    mean_x = sum(point[0] for point in points) / count
    mean_y = sum(point[1] for point in points) / count
    sxx = sum((point[0] - mean_x) ** 2 for point in points)
    if sxx <= 0:
        return None
    sxy = sum((point[0] - mean_x) * (point[1] - mean_y) for point in points)
    slope = sxy / sxx
    if round(slope, 1) == 0:
        slope = 0.0
    intercept = mean_y - slope * mean_x
    first = slope * points[0][0] + intercept
    last = slope * points[-1][0] + intercept
    return {
        "slope": round(slope, 1),
        "direction": trend_direction(slope),
        "sessions": count,
        "from": round(first, 1),
        "to": round(last, 1),
    }


def best_trend(rows):
    """Style with the highest rising slope, or None when nothing rises."""
    scored = []
    for row in rows:
        if len(row) < 4:
            continue
        data = session_slope(row[3])
        if data is not None:
            scored.append((str(row[0]), data["slope"]))
    if not scored:
        return None
    name, slope = max(scored, key=lambda item: (item[1], item[0]))
    return (name, slope) if slope >= TREND_FLAT else None


def _median_html(rows):
    if not any(len(row) > 3 and row[3] for row in rows):
        return ""
    lines = []
    for row in rows:
        name = row[0]
        scores = row[3] if len(row) > 3 else []
        value = median_score(scores)
        label = escape(str(name))
        if value is None:
            lines.append(
                '<div class="ret-row" data-median-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">needs one scored session</div>'
                "</div>" % (label, label)
            )
            continue
        lines.append(
            '<div class="ret-row" data-median-style="%s" data-median="%g">'
            '<div class="name">%s</div>'
            '<div class="ret-pairs median-one">'
            '<div class="ret-cell"><span class="ret-label">median</span>'
            '<div class="ret-track"><span class="bar %s" style="width:%g%%"></span></div>'
            '<b>%d%%</b></div></div>'
            "</div>" % (label, value, label, _tone(value), value, int(round(value)))
        )
    if not lines:
        return ""
    return (
        '<h2 id="median-heading">Typical session score</h2>'
        '<p>Median of every scored session. One bad run moves this bar less '
        "than the worst-session bar.</p>"
        '<div class="ret-list">%s</div>' % "\n".join(lines)
    )


def _spread_html(rows):
    parts = []
    for row in rows:
        if len(row) < 4:
            continue
        value = spread(row[3])
        if value is None:
            continue
        parts.append(
            '<div class="ret-row spread-row" data-spread="%s">'
            '<div class="name">%s</div>'
            '<div class="ret-track"><span class="bar mid" style="width:%g%%"></span></div>'
            '<div class="count">%g</div>'
            "</div>" % (escape(str(row[0])), escape(str(row[0])), value, value)
        )
    if not parts:
        return ""
    return (
        '<h2 id="spread-heading">Score spread by playstyle</h2>'
        '<p>Best scored session minus worst scored session. '
        'A wide bar means the style swings more.</p>'
        '<div class="ret-list">%s</div>' % "\n".join(parts)
    )


def recovery(scores):
    """Share of weak sessions followed by a strong session.

    Weak is below 40 and strong is 70 or more. A weak session at the end of
    the list has no later session, so it is not in the denominator. The
    function is read-only and keeps the order of the scored sessions.
    """
    values = [float(score) for score in scores
              if score is not None and score != ""]
    if not values:
        return None
    weak = [index for index, value in enumerate(values) if value < WEAK_MAX]
    followed = [index for index in weak if index + 1 < len(values)]
    recovered = sum(1 for index in followed if values[index + 1] >= STRONG_MIN)
    return {
        "weak": len(weak),
        "followed": len(followed),
        "recovered": recovered,
        "rate": round(100.0 * recovered / len(followed), 1) if followed else None,
        "weak_max": WEAK_MAX,
        "strong_min": STRONG_MIN,
    }


def _recovery_html(rows):
    if not any(len(row) > 3 and row[3] for row in rows):
        return ""
    lines = []
    for row in rows:
        name = row[0]
        scores = row[3] if len(row) > 3 else []
        data = recovery(scores)
        label = escape(str(name))
        if data is None:
            lines.append(
                '<div class="ret-row" data-recovery="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">needs one scored session</div>'
                "</div>" % (label, label)
            )
            continue
        if data["weak"] == 0:
            lines.append(
                '<div class="ret-row" data-recovery="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no weak session under %d</div>'
                "</div>" % (label, label, WEAK_MAX)
            )
            continue
        if data["followed"] == 0:
            lines.append(
                '<div class="ret-row" data-recovery="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">weak session has no later session</div>'
                "</div>" % (label, label)
            )
            continue
        rate = data["rate"]
        lines.append(
            '<div class="ret-row" data-recovery="%s" data-rate="%g">'
            '<div class="name">%s</div>'
            '<div class="ret-pairs recovery-one">'
            '<div class="ret-cell"><span class="ret-label">rate</span>'
            '<div class="ret-track" role="img" aria-label="%s: %d percent recovery, %d of %d weak sessions">'
            '<span class="bar %s" style="width:%g%%" aria-hidden="true"></span></div>'
            '<b>%d%%</b></div>'
            '<span class="rec-count">%d of %d weak runs</span>'
            "</div></div>"
            % (label, rate, label, label, int(round(rate)), data["recovered"],
               data["followed"], _tone(rate), rate, int(round(rate)),
               data["recovered"], data["followed"])
        )
    return (
        '<h2 id="recovery-heading">Recovery after a weak session</h2>'
        '<p>A weak session scores under %d. A strong next session scores %d '
        'or more. The bar is the share of weak sessions with a scored session '
        "after them. The count shows recovered runs out of weak runs with a next session.</p>"
        '<div class="ret-list">%s</div>' % (WEAK_MAX, STRONG_MIN, "\n".join(lines))
    )


def band_label(score):
    """Short text band for one score; never rely on colour alone."""
    if score is None or score == "":
        return "no score"
    value = float(score)
    if value >= STRONG_MIN:
        return "strong"
    if value >= WEAK_MAX:
        return "middle"
    return "weak"


def _floor_html(rows):
    if not any(len(row) > 3 and row[3] for row in rows):
        return ""
    lines = []
    for row in rows:
        name = row[0]
        scores = row[3] if len(row) > 3 else []
        data = floor_score(scores)
        label = escape(str(name))
        if data is None:
            lines.append(
                '<div class="ret-row floor-row" data-floor="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">needs one scored session</div>'
                "</div>" % (label, label)
            )
            continue
        note = "%d of %d runs" % (data["used"], data["total"])
        if data["used"] < FLOOR_DEPTH:
            note += " - needs %d" % FLOOR_DEPTH
        lines.append(
            '<div class="ret-row floor-row" data-floor="%s" data-floor-score="%g">'
            '<div class="name">%s</div>'
            '<div class="ret-track" role="img" aria-label="%s: three-run floor %d percent, mean of %d of %d runs">'
            '<span class="bar %s" style="width:%g%%" aria-hidden="true"></span></div>'
            '<b class="count">%d%%</b>'
            '<span class="rec-count">%s</span>'
            "</div>"
            % (label, data["score"], label, label, int(round(data["score"])),
               data["used"], data["total"], _tone(data["score"]),
               data["score"], int(round(data["score"])), note)
        )
    return (
        '<h2 id="floor-heading">Three-run floor</h2>'
        '<p>The mean of the three lowest scored sessions. Repeated weak runs '
        'pull this bar down, but one bad run moves it less than the single '
        'worst-session bar. A style with fewer than three runs shows its count.</p>'
        '<div class="ret-list">%s</div>' % "\n".join(lines)
    )


def ledger(rows):
    """Every session score in log order, including unscored gaps."""
    result = []
    for row in rows:
        if len(row) < 4:
            continue
        name = str(row[0])
        for index, score in enumerate(row[3], 1):
            value = None if score is None or score == "" else round(float(score), 1)
            result.append((name, index, value, band_label(value)))
    return result


def _band_tally(data):
    counts = {"strong": 0, "middle": 0, "weak": 0, "no score": 0}
    for _name, _index, _score, band in data:
        counts[band] += 1
    return "Bands: %d strong, %d middle, %d weak, %d no score." % (
        counts["strong"], counts["middle"], counts["weak"], counts["no score"])


def _ledger_html(rows):
    data = ledger(rows)
    if not data or not any(item[2] is not None for item in data):
        return ""
    lines = []
    for name, index, score, band in data:
        label = escape(name)
        value = "-" if score is None else "%g%%" % score
        lines.append(
            '<tr data-ledger-style="%s" data-session="%d">'
            '<th scope="row">%s</th><td>%d</td><td>%s</td><td>%s</td></tr>'
            % (label, index, label, index, value, band)
        )
    return (
        '<h2 id="session-ledger">Session ledger</h2>'
        '<p>Every session in log order. This table is the text alternative '
        'for the charts. A dash means no score, not zero.</p>'
        '<p class="ledger-tally">%s</p>'
        '<div class="table-wrap" role="region" aria-label="Session ledger table" tabindex="0">'
        '<table class="ledger">'
        '<caption>Session scores by playstyle</caption>'
        '<thead><tr><th scope="col">Playstyle</th><th scope="col">Session</th>'
        '<th scope="col">Score</th><th scope="col">Band</th></tr></thead>'
        '<tbody>%s</tbody></table></div>'
        % (_band_tally(data), "\n".join(lines))
    )


def _row_html(name, score, best):
    bar = geometry(score)
    label = escape(str(name))
    if bar is None:
        return (
            '<div class="row missing" data-style="%s">'
            '<div class="name">%s</div>'
            '<div class="track gap"><span>no scored session</span></div>'
            '<div class="count">-</div>'
            "</div>"
        ) % (label, label)
    marker = '<span class="best">best</span>' if best else ""
    return (
        '<div class="row" data-style="%s">'
        '<div class="name">%s%s</div>'
        '<div class="track" role="img" aria-label="%s: worst session %d percent">'
        '<span class="bar %s" style="width:%g%%" aria-hidden="true"></span></div>'
        '<div class="count">%d%%</div>'
        "</div>"
    ) % (label, label, marker, label, int(round(bar["score"])),
         _tone(bar["score"]), bar["score"], int(round(bar["score"])))


def _retention_html(rows):
    if not any(len(row) > 3 and row[3] for row in rows):
        return ""
    lines = []
    for row in rows:
        name = row[0]
        scores = row[3] if len(row) > 3 else []
        data = retention(scores)
        label = escape(str(name))
        if data is None:
            lines.append(
                '<div class="ret-row" data-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">needs two scored sessions</div>'
                "</div>" % (label, label)
            )
            continue
        cells = []
        for key in ("older", "newer"):
            rate = data[key]
            tone = _tone(rate)
            cells.append(
                '<div class="ret-cell"><span class="ret-label">%s</span>'
                '<div class="ret-track"><span class="bar %s" style="width:%g%%"></span></div>'
                '<b>%d%%</b></div>'
                % (key, tone, rate, int(round(rate)))
            )
        lines.append(
            '<div class="ret-row" data-style="%s">'
            '<div class="name">%s</div>'
            '<div class="ret-pairs">%s</div>'
            "</div>" % (label, label, "".join(cells))
        )
    if not lines:
        return ""
    return (
        '<h2 id="retention-heading">Strong-session rate</h2>'
        '<p>Share of sessions at or above %d, older half against newer half. '
        "A flat bar means the style kept the same share of strong sessions.</p>"
        '<div class="ret-list">%s</div>' % (STRONG_MIN, "\n".join(lines))
    )


def _session_count(count):
    """One short label with a correct singular."""
    return "1 session" if count == 1 else "%d sessions" % count


def timeline(rows):
    """Scored sessions in log order, with None for an unscored gap."""
    result = []
    for row in rows:
        if len(row) < 4:
            continue
        values = [None if score is None or score == "" else round(float(score), 1)
                  for score in row[3]]
        if any(value is not None for value in values):
            result.append((str(row[0]), values))
    return result


def _sparkline(name, values):
    """Hand-built SVG columns with a dashed fitted line.

    The viewBox is fixed and stretched to the row width, so a long log keeps
    every session visible. The score is in a title, a data attribute and the
    ledger. The line is not the only copy of the trend.
    """
    width, height = 600.0, 96.0
    top_pad, bottom_pad = 8.0, 8.0
    plot = height - top_pad - bottom_pad
    count = len(values)
    slot = width / count
    fit = session_slope(values)

    def x(index):
        return (index + 0.5) * slot

    def y(score):
        return top_pad + plot - max(0.0, min(100.0, score)) / 100.0 * plot

    parts = [
        '<line class="spark-axis" x1="0" y1="%g" x2="%g" y2="%g"></line>'
        % (height - bottom_pad, width, height - bottom_pad)
    ]
    for index, score in enumerate(values):
        if score is None:
            parts.append(
                '<rect class="spark-gap" data-session="%d" x="%g" y="%g" '
                'width="4" height="12"><title>session %d: no score</title></rect>'
                % (index + 1, x(index) - 2, height - bottom_pad - 12, index + 1)
            )
            continue
        bar_height = max(1.5, plot * max(0.0, min(100.0, score)) / 100.0)
        bar_width = max(2.0, min(26.0, slot * 0.62))
        parts.append(
            '<rect class="spark-bar %s" data-session="%d" data-score="%g" '
            'x="%g" y="%g" width="%g" height="%g">'
            '<title>session %d: %g</title></rect>'
            % (_tone(score), index + 1, score,
               x(index) - bar_width / 2.0, height - bottom_pad - bar_height,
               bar_width, bar_height, index + 1, score)
        )
    scored = [index for index, score in enumerate(values) if score is not None]
    if fit is not None:
        first, last = scored[0], scored[-1]
        parts.append(
            '<line class="spark-fit" x1="%g" y1="%g" x2="%g" y2="%g"></line>'
            % (x(first), y(fit["from"]), x(last), y(fit["to"]))
        )
        label = ("%s: %d sessions. Scores from %g to %g. Trend %s, %+g "
                 "points per session." % (name, count, values[first],
                                          values[last], fit["direction"],
                                          fit["slope"]))
    elif count == 1:
        label = "%s: one scored session. A trend needs two." % name
    else:
        label = "%s: no scored session." % name
    return (
        '<svg class="spark" viewBox="0 0 %g %g" preserveAspectRatio="none" '
        'role="img" aria-label="%s">%s</svg>'
        % (width, height, escape(label), "".join(parts))
    )


def _timeline_html(rows):
    data = timeline(rows)
    if not data:
        return ""
    lines = []
    for name, values in data:
        lines.append(
            '<div class="time-row" data-style="%s">'
            '<div class="name">%s</div>'
            '<div class="time-plot">%s</div>'
            '<b class="count">%s</b></div>'
            % (escape(name), escape(name), _sparkline(name, values),
               _session_count(len(values)))
        )
    return (
        '<h2 id="timeline-heading">Session score timeline</h2>'
        '<p>One column per session in log order, oldest to newest. '
        'The dashed line is the fitted score trend. A dashed stub is a '
        'session with no score, not a zero score.</p>'
        '<div class="time-list">%s</div>' % "\n".join(lines)
    )


def _distribution_html(rows):
    data = distribution(rows)
    if not data:
        return ""
    lines = []
    for name, bucket in data:
        total = bucket["total"]
        parts = []
        for key, label in (("low", "under 40"), ("mid", "40 to 69"),
                           ("high", "70 and up")):
            count = bucket[key]
            width = 100.0 * count / total
            if count:
                parts.append(
                    '<span class="dist-part %s" style="width:%g%%" '
                    'title="%s: %d of %d">%d</span>'
                    % (key, width, label, count, total, count)
                )
        lines.append(
            '<div class="dist-row" data-style="%s"><div class="name">%s'
            '</div><div class="dist-track">%s</div>'
            '<b class="count">%s</b></div>'
            % (escape(name), escape(name), "".join(parts), _session_count(total))
        )
    return (
        '<h2 id="distribution-heading">Session score distribution</h2>'
        '<p>Each bar splits the scored sessions into under 40, 40 to 69, '
        'and 70 and up. The number inside each part is its session count.</p>'
        '<div class="dist-list">%s</div>' % "\n".join(lines)
    )


def _peak_html(rows):
    """Best three-session mean per style, with the gap to the latest three."""
    def scores_of(row):
        return row[3] if len(row) > 3 else []

    prepared = [(row, peak_window(scores_of(row))) for row in rows]
    if not any(data is not None for _row, data in prepared):
        return ""
    lines = []
    for row, data in prepared:
        name = str(row[0])
        label = escape(name)
        if data is None:
            lines.append(
                '<div class="recent-row peak-row" data-peak-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">needs three scored sessions in a row</div>'
                "</div>" % (label, label)
            )
            continue
        bars = []
        for index, score in enumerate(data["window"], 1):
            bars.append(
                '<span class="recent-bar %s" data-session="%d" '
                'data-score="%g" style="height:%g%%" '
                'title="session %d: %g"></span>'
                % (_tone(score), index, score, max(2.0, score), index, score)
            )
        if data["current"] is None:
            tag = "current window has a gap"
            direction = "level"
            now = "now: gap"
        elif data["delta"] == 0:
            tag = "at peak"
            direction = "up"
            now = "now %g" % data["current"]
        else:
            tag = "%+g vs peak" % data["delta"]
            direction = "down" if data["delta"] <= -1 else "level"
            now = "now %g" % data["current"]
        aria = ("%s: peak mean %g percent, sessions %d to %d. %s. "
                "The three bars are those sessions."
                % (name, data["mean"], data["from"], data["to"], now))
        note = "sessions %d-%d" % (data["from"], data["to"])
        note += " - " + now
        lines.append(
            '<div class="recent-row peak-row" data-peak-style="%s" '
            'data-peak="%g" data-now="%s">'
            '<div class="name">%s</div>'
            '<div class="recent-bars" role="img" aria-label="%s">%s</div>'
            '<div class="recent-mean"><b>%g%%</b><span>peak mean</span></div>'
            '<div class="recent-side"><span class="recent-tag %s">%s</span>'
            '<span class="recent-note">%s</span></div>'
            "</div>"
            % (label, data["mean"],
               "" if data["current"] is None else "%g" % data["current"],
               label, escape(aria), "".join(bars), data["mean"],
               direction, escape(tag), escape(note))
        )
    return _section(
        '<h2 id="peak-heading">Peak window</h2>'
        '<p>The best mean of three scored sessions in a row. The tag compares '
        'the latest three sessions, so a steady style can still sit below its '
        'own best run. A gap breaks a run; a missing score is not a zero.</p>'
        '<div class="recent-list">%s</div>' % "\n".join(lines)
    )


def _streak_html(rows):
    """Longest strong run per style, with one flat mark per saved session."""
    def scores_of(row):
        return row[3] if len(row) > 3 else []

    prepared = [(row, strong_streak(scores_of(row))) for row in rows]
    if not any(data is not None for _row, data in prepared):
        return ""
    lines = []
    for row, data in prepared:
        name = str(row[0])
        label = escape(name)
        if data is None:
            lines.append(
                '<div class="recent-row streak-row" data-streak-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no scored session</div>'
                "</div>" % (label, label)
            )
            continue
        if data["longest"] == 0:
            lines.append(
                '<div class="recent-row streak-row" data-streak-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no strong session yet</div>'
                "</div>" % (label, label)
            )
            continue
        cells = []
        for index, score in enumerate(scores_of(row), 1):
            if score is None or score == "":
                cells.append(
                    '<span class="streak-cell gap" data-session="%d" '
                    'title="session %d: no score"></span>' % (index, index)
                )
                continue
            value = float(score)
            tone = "strong" if value >= data["minimum"] else "weak"
            cells.append(
                '<span class="streak-cell %s" data-session="%d" '
                'title="session %d: %g"></span>'
                % (tone, index, index, value)
            )
        if data["current"] == data["longest"]:
            tag = "at the longest run"
            direction = "up"
        elif data["current"] == 0:
            tag = "no run now"
            direction = "level"
        else:
            tag = "%d short of the longest" % (data["longest"] - data["current"])
            direction = "down"
        if data["current"]:
            now = "now %d in a row" % data["current"]
        else:
            why = "last session is weak" if data["last"] == "weak" \
                else "last session has no score"
            now = "now: none (%s)" % why
        span = ("session %d" % data["from"] if data["from"] == data["to"]
                else "sessions %d to %d" % (data["from"], data["to"]))
        count = "session" if data["longest"] == 1 else "sessions"
        aria = ("%s: longest strong run %d %s, %s, %s. Solid marks a session "
                "at %d or more, light marks a session under %d, dashed marks "
                "no score."
                % (name, data["longest"], count, span, now, data["minimum"],
                   data["minimum"]))
        note = "sessions %d-%d - %s" % (data["from"], data["to"], now)
        lines.append(
            '<div class="recent-row streak-row" data-streak-style="%s" '
            'data-longest="%d" data-current="%d">'
            '<div class="name">%s</div>'
            '<div class="streak-strip" role="img" aria-label="%s">%s</div>'
            '<div class="recent-mean"><b>%d</b><span>longest run</span></div>'
            '<div class="recent-side"><span class="recent-tag %s">%s</span>'
            '<span class="recent-note">%s</span></div>'
            "</div>"
            % (label, data["longest"], data["current"], label, escape(aria),
               "".join(cells), data["longest"], direction, escape(tag),
               escape(note))
        )
    return _section(
        '<h2 id="streak-heading">Strong streak</h2>'
        '<p>The longest run of sessions at %d or more in a row. The tag '
        'compares the run that is still alive at the newest session. A gap '
        'breaks a run: a session with no score is not a strong session.</p>'
        '<div class="recent-list">%s</div>' % (STRONG_MIN, "\n".join(lines))
    )


def _recent_html(rows):
    """Last few sessions per style, with their mean and the median gap."""
    if not any(len(row) > 3 and any(score is not None and score != ""
                                    for score in row[3]) for row in rows):
        return ""
    lines = []
    for row in rows:
        name = row[0]
        scores = row[3] if len(row) > 3 else []
        data = recent_form(scores)
        label = escape(str(name))
        if data is None:
            lines.append(
                '<div class="recent-row" data-recent-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no scored session</div>'
                "</div>" % (label, label)
            )
            continue
        window_label = "%d %s" % (
            len(data["window"]),
            "session" if len(data["window"]) == 1 else "sessions")
        if not data["scored"]:
            lines.append(
                '<div class="recent-row" data-recent-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no score in the last %s</div>'
                "</div>" % (label, label, window_label)
            )
            continue
        bars = []
        for index, score in enumerate(data["window"], 1):
            if score is None:
                bars.append(
                    '<span class="recent-gap" data-session="%d" '
                    'title="session %d: no score"></span>' % (index, index)
                )
            else:
                bars.append(
                    '<span class="recent-bar %s" data-session="%d" '
                    'data-score="%g" style="height:%g%%" '
                    'title="session %d: %g"></span>'
                    % (_tone(score), index, score, max(2.0, score),
                       index, score)
                )
        if data["direction"] == "none":
            tag = "median unknown"
        elif data["direction"] == "level":
            tag = "level with median"
        else:
            tag = "%+g vs median" % data["delta"]
        aria = ("%s: last %s, mean %g percent, %s. "
                "A dashed stub is a session with no score."
                % (label, window_label, data["mean"], tag))
        note = "median %g" % data["median"] if data["median"] is not None else "no median"
        note += " - %d of %d scored" % (len(data["scored"]), len(data["window"]))
        lines.append(
            '<div class="recent-row" data-recent-style="%s" '
            'data-mean="%g" data-delta="%s">'
            '<div class="name">%s</div>'
            '<div class="recent-bars" role="img" aria-label="%s">%s</div>'
            '<div class="recent-mean"><b>%g%%</b><span>recent mean</span></div>'
            '<div class="recent-side"><span class="recent-tag %s">%s</span>'
            '<span class="recent-note">%s</span></div>'
            "</div>"
            % (label, data["mean"],
               "" if data["delta"] is None else "%g" % data["delta"],
               label, escape(aria), "".join(bars), data["mean"],
               data["direction"], escape(tag), escape(note))
        )
    return _section(
        '<h2 id="recent-heading">Recent form</h2>'
        '<p>The last five sessions in log order. The large number is their '
        'mean, not the overall median. The tag compares the two, so a style can '
        'be strong overall and still be falling now. A dashed stub is a '
        'session with no score, not a zero.</p>'
        '<div class="recent-list">%s</div>' % "\n".join(lines)
    )


def _summary_html(rows, data=None):
    data = data or summary(rows)
    lowest = "none" if data["lowest"] is None else "%s (%d%%)" % (
        data["lowest"][0], int(round(data["lowest"][1])))
    consistent = "none" if data["consistent"] is None else "%s (%g)" % (
        data["consistent"][0], data["consistent"][1])
    best = "none" if data["best"] is None else "%s (%d%%)" % (
        data["best"][0], int(round(data["best"][1])))
    floor = "none" if data["floor"] is None else "%s (%d%%)" % (
        data["floor"][0], int(round(data["floor"][1])))
    peak = data.get("peak")
    peak = "none" if peak is None else "%s (%g%%)" % (peak[0], peak[1])
    steepest = "none"
    if data["steepest"] is not None:
        steepest = "%s (%+g/session)" % (data["steepest"][0], data["steepest"][1])
    info = report_status(rows)
    return (
        '<div class="summary">'
        '<div class="stat"><span>styles</span><b>%d</b></div>'
        '<div class="stat"><span>scored</span><b>%d</b></div>'
        '<div class="stat wide"><span>session coverage</span><b>%d of %d (%g%%)</b></div>'
        '<div class="stat wide"><span>lowest worst session</span><b>%s</b></div>'
        '<div class="stat wide"><span>most consistent</span><b>%s</b></div>'
        '<div class="stat wide"><span>best session</span><b>%s</b></div>'
        '<div class="stat wide"><span>best three-run floor</span><b>%s</b></div>'
        '<div class="stat wide"><span>best peak window</span><b>%s</b></div>'
        '<div class="stat wide"><span>steepest rise</span><b>%s</b></div>'
        "</div>"
    ) % (data["styles"], data["scored"], info["scored"],
         info["total_sessions"], info["coverage"], escape(lowest),
         escape(consistent), escape(best), escape(floor), escape(peak),
         escape(steepest))


def _section(html):
    """Wrap a non-empty block; a missing block leaves no gap."""
    if not html or not html.strip():
        return ""
    return '<section class="section">\n%s\n</section>' % html


def _trend_html(rows):
    """One fitted slope per style, with a text direction and no colour key."""
    if not any(len(row) > 3 and any(score is not None and score != ""
                                    for score in row[3]) for row in rows):
        return ""
    lines = []
    for row in rows:
        name = row[0]
        scores = row[3] if len(row) > 3 else []
        data = session_slope(scores)
        label = escape(str(name))
        if data is None:
            lines.append(
                '<div class="ret-row trend-row" data-trend-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">needs two scored sessions</div>'
                "</div>" % (label, label)
            )
            continue
        lines.append(
            '<div class="ret-row trend-row" data-trend-style="%s" '
            'data-slope="%g" data-direction="%s">'
            '<div class="name">%s</div>'
            '<div class="trend-value"><b>%+g</b>'
            '<span>points per session</span></div>'
            '<span class="trend-tag %s">%s</span>'
            '<div class="trend-fit">fit %g to %g over %d sessions</div>'
            "</div>"
            % (label, data["slope"], data["direction"], label,
               data["slope"], data["direction"], data["direction"],
               data["from"], data["to"], data["sessions"])
        )
    return _section(
        '<h2 id="trend-heading">Score trend</h2>'
        '<p>A least-squares line through the scored sessions. The value is '
        'points per session: +%g or more is rising, -%g or less is falling, '
        'and the space between is flat. A style needs two scored sessions.</p>'
        '<div class="ret-list">%s</div>'
        % (TREND_FLAT, TREND_FLAT, "\n".join(lines))
    )


def headline(rows, data=None):
    """One plain sentence about the strongest result on the page."""
    data = data or summary(rows)
    if not data["scored"]:
        return "No session has a score yet. Add a match log with a match frame."
    parts = []
    if data["floor"] is not None:
        parts.append("%s has the best three-run floor at %d%%." % (
            data["floor"][0], int(round(data["floor"][1]))))
    if data["steepest"] is not None:
        parts.append("%s is rising fastest at %+g points per session." % (
            data["steepest"][0], data["steepest"][1]))
    elif data["lowest"] is not None and (
            data["floor"] is None or data["lowest"][0] != data["floor"][0]):
        parts.append("%s has the lowest worst session at %d%%." % (
            data["lowest"][0], int(round(data["lowest"][1]))))
    return " ".join(parts)


def _status_html(rows):
    """A short status line, so the page never starts without a clear state."""
    info = report_status(rows)
    if info["state"] == "empty":
        return (
            '<div class="status no-data" role="status">'
            '<b>No data</b><span>No scored session yet. Add a match log with '
            'at least one match frame, then run the replay again.</span></div>'
        )
    if info["state"] == "partial":
        return (
            '<div class="status partial" role="status"><b>Partial data</b>'
            '<span>%d of %d sessions scored. Replay the %d %s with no score '
            'to fill the coverage.</span></div>'
            % (info["scored"], info["total_sessions"], info["gaps"],
               "session" if info["gaps"] == 1 else "sessions")
        )
    styles = info["styles"]
    sessions = info["sessions"]
    return (
        '<div class="status ready" role="status"><b>Report ready</b>'
        '<span>%d %s, %d scored %s</span></div>'
        % (styles, "style" if styles == 1 else "styles", sessions,
           "session" if sessions == 1 else "sessions")
    )


def _coverage_html(rows):
    """One flat coverage bar per style, plus the total.

    A missing score is a gap and gets its own word. The bar is a support, not
    the only copy: each row shows the count and the gap count as text.
    """
    data = coverage(rows)
    if not data:
        return ""
    lines = []
    for name, scored, total, gaps in data:
        label = escape(name)
        percent = round(100.0 * scored / total, 1)
        gap_text = "1 gap" if gaps == 1 else "%d gaps" % gaps
        session_word = "session" if total == 1 else "sessions"
        aria = ("%s: %d of %d %s scored, %g percent, %s."
                % (label, scored, total, session_word, percent, gap_text))
        tone = "good" if scored == total else "mid"
        lines.append(
            '<div class="coverage-row" data-coverage-style="%s" '
            'data-scored="%d" data-total="%d">'
            '<div class="name">%s</div>'
            '<div class="coverage-body">'
            '<div class="coverage-track" role="img" aria-label="%s">'
            '<span class="bar %s" style="width:%g%%" aria-hidden="true"></span>'
            '</div><div class="coverage-meta"><span>%d of %d %s</span>'
            '<span>%s</span></div></div>'
            '<b class="count">%g%%</b></div>'
            % (label, scored, total, label, escape(aria), tone, percent,
               scored, total, session_word, gap_text, percent)
        )
    info = report_status(rows)
    if info["gaps"]:
        total_note = " %d %s need a log." % (
            info["gaps"], "gap" if info["gaps"] == 1 else "gaps")
    else:
        total_note = " every session has a score."
    return _section(
        '<h2 id="coverage-heading">Session coverage</h2>'
        '<p>How many saved sessions have a score. A gap is a session with no '
        'score, not a zero. A partial report keeps the scores it has and names '
        'the missing logs.</p>'
        '<div class="coverage-list">%s</div>'
        '<p class="coverage-total"><b>%d of %d %s scored (%g%%)</b>%s</p>'
        % ("\n".join(lines), info["scored"], info["total_sessions"],
           "session" if info["total_sessions"] == 1 else "sessions",
           info["coverage"], total_note)
    )


def _range_html(rows):
    """A flat range bar: worst to best, with the median and the 70 mark."""
    lines = []
    has_range = False
    for row in rows:
        name = str(row[0])
        scores = row[3] if len(row) > 3 else []
        data = session_range(scores)
        label = escape(name)
        if data is None:
            lines.append(
                '<div class="range-row range-gap" data-range-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no scored session</div>'
                "</div>" % (label, label)
            )
            continue
        has_range = True
        low, median, high = data["low"], data["median"], data["high"]
        aria = ("%s: range %g to %g, median %g, %d %s. "
                "The dashed line marks 70, the strong band."
                % (name, low, high, median, data["sessions"],
                   "session" if data["sessions"] == 1 else "sessions"))
        lines.append(
            '<div class="range-row" data-range-style="%s" data-low="%g" '
            'data-median="%g" data-high="%g">'
            '<div class="name">%s</div>'
            '<div class="range-body">'
            '<div class="range-track" role="img" aria-label="%s">'
            '<span class="range-band" style="left:%g%%;width:%g%%"></span>'
            '<span class="range-tick" style="left:%g%%"></span>'
            '<span class="range-strong" style="left:70%%"></span>'
            '</div>'
            '<div class="range-labels"><span>%g low</span>'
            '<span>%g median</span><span>%g best</span></div>'
            '</div></div>'
            % (label, low, median, high, label, escape(aria), low,
               high - low, median, low, median, high)
        )
    if not has_range:
        return ""
    return _section(
        '<h2 id="range-heading">Session range</h2>'
        '<p>Worst to best scored session on the same 0-100 scale. The dark '
        'tick is the median. The dashed line is the 70 strong mark. A short '
        "band means the sessions sit close together.</p>"
        '<div class="range-list">%s</div>' % "\n".join(lines)
    )


def _consistency_html(rows):
    """One mark per scored session: inside or outside the median band.

    The large number is the share of sessions within ten points of the style
    median. The strip repeats every session, so the count has a picture. A
    gap keeps its dashed stub and stays out of both sides of the count.
    """
    lines = []
    has_rows = False
    for row in rows:
        name = str(row[0])
        scores = row[3] if len(row) > 3 else (
            [] if row[1] is None or row[1] == "" else [row[1]])
        data = consistency(scores)
        label = escape(name)
        if data is None:
            lines.append(
                '<div class="recent-row" data-consistency-style="%s">'
                '<div class="name">%s</div>'
                '<div class="ret-gap">no scored session</div>'
                "</div>" % (label, label)
            )
            continue
        has_rows = True
        center = data["median"]
        marks = []
        for index, score in enumerate(scores, 1):
            if score is None or score == "":
                marks.append(
                    '<span class="recent-gap" data-session="%d" '
                    'title="session %d: no score"></span>' % (index, index)
                )
                continue
            value = round(float(score), 1)
            inside = abs(value - center) <= data["band"]
            marks.append(
                '<span class="recent-bar %s" data-session="%d" '
                'data-score="%g" data-inside="%d" style="height:%g%%" '
                'title="session %d: %g"></span>'
                % ("good" if inside else "light", index, value,
                   1 if inside else 0, max(2.0, value), index, value)
            )
        sessions = "session" if data["scored"] == 1 else "sessions"
        if data["pct"] >= 70:
            tag, direction = "steady", "up"
        elif data["pct"] < 50:
            tag, direction = "wide", "down"
        else:
            tag, direction = "mixed", "level"
        aria = ("%s: %d of %d %s within %g points of the median %g, %g percent."
                % (name, data["inside"], data["scored"], sessions,
                   data["band"], center, data["pct"]))
        note = "%d of %d · median %g" % (data["inside"], data["scored"],
                                          center)
        lines.append(
            '<div class="recent-row" data-consistency-style="%s" '
            'data-inside="%d" data-scored="%d" data-band="%g">'
            '<div class="name">%s</div>'
            '<div class="recent-bars" role="img" aria-label="%s">%s</div>'
            '<div class="recent-mean"><b>%g%%</b><span>near the median</span></div>'
            '<div class="recent-side"><span class="recent-tag %s">%s</span>'
            '<span class="recent-note">%s</span></div>'
            "</div>"
            % (label, data["inside"], data["scored"], data["band"], label,
               escape(aria), "".join(marks), data["pct"], direction, tag,
               escape(note))
        )
    if not has_rows:
        return ""
    return _section(
        '<h2 id="consistency-heading">Consistency band</h2>'
        '<p>The share of scored sessions within %g points of the style '
        'median. One flat mark per session: solid inside the band, light '
        'outside it, dashed for a session with no score. A wide band means '
        'one style answers very differently from match to match.</p>'
        '<div class="recent-list">%s</div>'
        % (CONSISTENCY_BAND, "\n".join(lines))
    )


def _worst_html(rows):
    scored = any(row[1] is not None and row[1] != "" for row in rows)
    if scored:
        body = "\n".join(_row_html(row[0], row[1], row[2]) for row in rows)
    else:
        body = ('<p class="empty">No scored session in these logs. '
                "The chart needs at least one session with frames.</p>")
    return _section(
        '<h2 id="worst-heading">Worst session</h2>'
        '<p>The lowest scored session for each style. The best mark is the '
        'highest worst session on these logs; ties share it.</p>%s' % body
    )


def _record_html(rows):
    """Wins, draws, losses and goals from the result line of each log.

    The bar is a summary, not the only copy. The table under it repeats every
    count as text, and a style without a result line gets a gap, not a 0-0.
    """
    data = []
    for row in rows:
        if len(row) < 4:
            continue
        data.append((str(row[0]), row[4] if len(row) > 4 else None))
    if not any(record for _name, record in data):
        return ""
    lines = []
    table = []
    for name, record in data:
        label = escape(name)
        if record is None:
            lines.append(
                '<div class="record-row" data-record-style="%s">'
                '<div class="name">%s</div>'
                '<div class="record-gap">no result line in these logs</div>'
                "</div>" % (label, label)
            )
            table.append(
                '<tr data-record-table="%s"><th scope="row">%s</th>'
                '<td>-</td><td>-</td><td>-</td><td>no result</td></tr>'
                % (label, label)
            )
            continue
        total = record["decided"]
        parts = []
        for key, css, one, many in (("wins", "win", "win", "wins"),
                                    ("draws", "draw", "draw", "draws"),
                                    ("losses", "loss", "loss", "losses")):
            count = record[key]
            if not count:
                continue
            word = one if count == 1 else many
            parts.append(
                '<span class="record-seg %s" style="width:%g%%" '
                'title="%d %s"></span>'
                % (css, 100.0 * count / total, count, word)
            )
        if record["goal_diff"] is None:
            goals = "goals missing on %d of %d" % (
                total - record["with_goals"], total)
        else:
            goals = "goals %d to %d (%+d)" % (
                record["goals_for"], record["goals_against"],
                record["goal_diff"])
        def counted(count, one, many):
            return "%d %s" % (count, one if count == 1 else many)

        aria = ("%s: %s, %s, %s. %s."
                % (name,
                   counted(record["wins"], "win", "wins"),
                   counted(record["draws"], "draw", "draws"),
                   counted(record["losses"], "loss", "losses"),
                   goals))
        lines.append(
            '<div class="record-row" data-record-style="%s" '
            'data-wins="%d" data-draws="%d" data-losses="%d">'
            '<div class="name">%s</div>'
            '<div class="record-track" role="img" aria-label="%s">%s</div>'
            '<div class="record-text"><b>%d W</b> / %d D / %d L</div>'
            '<div class="record-goals">%s</div></div>'
            % (label, record["wins"], record["draws"], record["losses"],
               label, escape(aria), "".join(parts), record["wins"],
               record["draws"], record["losses"], escape(goals))
        )
        goals_cell = "-"
        if record["goal_diff"] is not None:
            goals_cell = "%d-%d (%+d)" % (
                record["goals_for"], record["goals_against"],
                record["goal_diff"])
        table.append(
            '<tr data-record-table="%s"><th scope="row">%s</th>'
            '<td>%d</td><td>%d</td><td>%d</td><td>%s</td></tr>'
            % (label, label, record["wins"], record["draws"],
               record["losses"], escape(goals_cell))
        )
    return _section(
        '<h2 id="record-heading">Match record</h2>'
        '<p>Wins, draws and losses from the result line of each replayed log. '
        'The bar splits the counted results; the table repeats the counts as '
        'text. A log without a result line is a gap, not a 0-0.</p>'
        '<div class="record-list">%s</div>'
        '<div class="table-wrap" role="region" aria-label="Match results table" tabindex="0">'
        '<table class="record-table"><caption>Match results by playstyle</caption>'
        '<thead><tr><th scope="col">Playstyle</th><th scope="col">Wins</th>'
        '<th scope="col">Draws</th><th scope="col">Losses</th>'
        '<th scope="col">Goals</th></tr></thead>'
        '<tbody>%s</tbody></table></div>'
        % ("\n".join(lines), "\n".join(table))
    )


def _contents_html(items):
    """A contents list with one real anchor per section on the page."""
    if not items:
        return ""
    links = "".join(
        '<li><a href="#%s">%s</a></li>' % (anchor, escape(str(label)))
        for anchor, label in items
    )
    return (
        '<nav class="contents" id="contents" aria-label="Report sections">'
        '<span class="contents-label">Contents</span>'
        '<ol>%s</ol></nav>' % links
    )


def render(rows, title="Worst session by playstyle"):
    """One HTML page from (name, score, best[, scores[, record]]) rows."""
    data = summary(rows)
    info = report_status(rows)
    ledger_html = _ledger_html(rows)
    blocks = [
        ("coverage-heading", "Session coverage", _coverage_html(rows)),
        ("recent-heading", "Recent form", _recent_html(rows)),
        ("peak-heading", "Peak window", _peak_html(rows)),
        ("streak-heading", "Strong streak", _streak_html(rows)),
        ("worst-heading", "Worst session", _worst_html(rows)),
        ("range-heading", "Session range", _range_html(rows)),
        ("consistency-heading", "Consistency band", _consistency_html(rows)),
        ("record-heading", "Match record", _record_html(rows)),
        ("trend-heading", "Score trend", _trend_html(rows)),
        ("timeline-heading", "Session timeline", _section(_timeline_html(rows))),
        ("distribution-heading", "Distribution", _section(_distribution_html(rows))),
        ("median-heading", "Typical score", _section(_median_html(rows))),
        ("floor-heading", "Three-run floor", _section(_floor_html(rows))),
        ("retention-heading", "Strong-session rate", _section(_retention_html(rows))),
        ("spread-heading", "Score spread", _section(_spread_html(rows))),
        ("recovery-heading", "Recovery", _section(_recovery_html(rows))),
        ("session-ledger", "Session ledger", _section(ledger_html)),
    ]
    present = [(anchor, label, html) for anchor, label, html in blocks
               if html.strip()]
    sections = "\n".join(html for _anchor, _label, html in present)
    contents = _contents_html([(anchor, label) for anchor, label, _html in present])
    skip = ('<a class="skip" href="#session-ledger">Skip to session data</a>'
            if ledger_html else
            '<a class="skip" href="#contents">Skip to contents</a>')
    headline_html = '<p class="headline">%s</p>' % escape(headline(rows, data))
    status_html = _status_html(rows)
    if info["state"] == "partial":
        state_note = "%d %s have no score. Replay those logs to fill the gap." % (
            info["gaps"], "session" if info["gaps"] == 1 else "sessions")
    elif info["state"] == "empty":
        state_note = "No session has a score yet."
    else:
        state_note = "Every saved session has a score."
    state_metric = (
        '<div class="state-metric"><b>%g%%</b><span>session coverage</span></div>'
        '<div class="coverage-mini" role="img" aria-label="%d of %d %s '
        'scored, %g percent"><span class="bar %s" style="width:%g%%" '
        'aria-hidden="true"></span></div>'
        '<p class="state-note">%s</p>'
    ) % (info["coverage"], info["scored"], info["total_sessions"],
         "session" if info["total_sessions"] == 1 else "sessions",
         info["coverage"], "good" if info["state"] == "ready" else "mid",
         info["coverage"], escape(state_note))
    state_html = status_html + state_metric
    summary_html = _summary_html(rows, data)
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>%s</title>
<style>
  :root { --paper: #f2eee4; --panel: #fffdf8; --ink: #12110f;
          --muted: #5b554a; --rule: #c9c1b1; --soft: #e8e1d2;
          --wash: #f8f4ea; --good: #17603a; --mid: #7d4c00;
          --bad: #9d2f24; }
  * { box-sizing: border-box; }
  html { background: var(--paper); }
  body { background: var(--paper); color: var(--ink); margin: 0;
         font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif;
         font-feature-settings: "kern" 1; }
  .masthead { background: var(--ink); color: var(--paper); display: flex;
              justify-content: space-between; gap: 12px; flex-wrap: wrap;
              padding: 12px 30px; border-bottom: 3px solid var(--good);
              font-family: ui-monospace, "Cascadia Mono", monospace;
              font-size: 11px; letter-spacing: .1em;
              text-transform: uppercase; }
  .masthead .byline { color: var(--rule); }
  main { max-width: 1080px; margin: 0 auto; padding: 30px 44px 28px;
         background: var(--panel); border-left: 1px solid var(--rule);
         border-right: 1px solid var(--rule); counter-reset: section; }
  .top { border-bottom: 3px solid var(--ink); padding-bottom: 18px; }
  .topline { display: flex; justify-content: space-between; gap: 8px 18px;
             align-items: baseline; flex-wrap: wrap; }
  .kicker, .report-id { color: var(--muted);
            font-family: ui-monospace, "Cascadia Mono", monospace;
            font-size: 10px; letter-spacing: .11em;
            text-transform: uppercase; }
  .report-id { text-align: right; }
  h1 { font-family: Georgia, "Times New Roman", serif;
       font-size: clamp(36px, 6vw, 56px); line-height: 1.02;
       font-weight: 700; letter-spacing: -.025em; margin: 7px 0 9px;
       text-wrap: balance; }
  p { margin: 0 0 16px; color: #2f2c27; max-width: 78ch; }
  .lede { font-size: 16px; color: var(--muted); max-width: 74ch; }
  .headline { border-left: 5px solid var(--ink); padding: 4px 0 4px 14px;
              margin: 16px 0 12px; font-size: 18px; line-height: 1.4;
              font-weight: 600; color: var(--ink); max-width: 80ch; }
  .status { display: flex; gap: 6px 12px; align-items: baseline;
            flex-wrap: wrap; margin: 10px 0 2px; padding: 8px 10px;
            border: 1px solid var(--rule); background: var(--wash);
            font-size: 13px; }
  .status b { font-family: ui-monospace, "Cascadia Mono", monospace;
              font-size: 10px; letter-spacing: .1em;
              text-transform: uppercase; }
  .status span { color: var(--muted); }
  .status.ready b { color: var(--good); }
  .status.no-data { border-color: var(--bad); background: #fbf1ee; }
  .status.no-data b { color: var(--bad); }
  .status.partial { border-color: var(--mid); background: #fdf6e8; }
  .status.partial b { color: var(--mid); }
  .cover { display: grid; grid-template-columns: minmax(0, 1fr) 250px;
           gap: 24px; align-items: start; }
  .state-card { border: 2px solid var(--ink); padding: 12px 14px;
                background: var(--wash); }
  .state-kicker { color: var(--muted); font-family: ui-monospace,
                  "Cascadia Mono", monospace; font-size: 10px;
                  letter-spacing: .1em; text-transform: uppercase; }
  .state-card .status { margin: 8px 0 10px; }
  .state-metric b { display: block; font-family: Georgia, "Times New Roman", serif;
                    font-size: 38px; line-height: 1;
                    font-variant-numeric: tabular-nums; }
  .state-metric span { display: block; color: var(--muted); font-size: 11px;
                       letter-spacing: .06em; text-transform: uppercase; }
  .coverage-mini { display: flex; height: 8px; margin: 8px 0;
                   background: var(--soft); }
  .state-note { margin: 0; color: var(--muted); font-size: 12px; }
  .recent-list { border-top: 1px solid var(--rule); }
  .recent-row { display: grid; grid-template-columns: 190px 120px 92px 1fr;
                gap: 12px; align-items: center; padding: 9px 0;
                border-bottom: 1px solid var(--soft); }
  .recent-bars { display: flex; align-items: flex-end; gap: 2px; height: 44px;
                 background: var(--soft); padding: 2px; }
  .recent-bar { flex: 1; display: block; background: var(--good);
                min-height: 2px; }
  .recent-bar.mid { background: var(--mid); }
  .recent-bar.bad { background: var(--bad); }
  .recent-gap { flex: 1; display: block; height: 12px; align-self: flex-end;
                border: 1px dashed var(--muted); }
  .streak-strip { display: flex; flex-wrap: wrap; gap: 2px;
                  align-items: flex-end; min-height: 26px; padding: 2px;
                  background: var(--soft); justify-self: start;
                  max-width: 100%%; }
  .streak-cell { display: block; width: 9px; height: 22px;
                 background: var(--panel); border: 1px solid var(--rule); }
  .streak-cell.strong { background: var(--good); border-color: var(--good); }
  .streak-cell.gap { background: transparent;
                     border: 1px dashed var(--muted); }
  .recent-mean b { display: block; font-family: Georgia, "Times New Roman", serif;
                   font-size: 26px; line-height: 1; font-weight: 700;
                   font-variant-numeric: tabular-nums; }
  .recent-mean span { display: block; margin-top: 2px; color: var(--muted);
                      font-size: 10px; letter-spacing: .06em;
                      text-transform: uppercase; }
  .recent-side { min-width: 0; }
  .recent-tag { display: inline-block; padding: 3px 6px; border: 1px solid;
                font-size: 11px; font-weight: 600; text-transform: uppercase;
                letter-spacing: .04em; }
  .recent-tag.up { color: var(--good); border-color: var(--good); }
  .recent-tag.down { color: var(--bad); border-color: var(--bad); }
  .recent-tag.level, .recent-tag.none { color: var(--mid);
                                        border-color: var(--mid); }
  .recent-note { display: block; margin-top: 4px; color: var(--muted);
                 font-size: 12px; }
  .ledger-tally { margin: 8px 0 0; color: var(--muted); font-size: 13px;
                  font-variant-numeric: tabular-nums; }
  .coverage-list { border-top: 1px solid var(--rule); }
  .coverage-row { display: grid; grid-template-columns: 190px 1fr 64px;
                  gap: 12px; align-items: center; padding: 10px 0;
                  border-bottom: 1px solid var(--soft); }
  .coverage-body { min-width: 0; }
  .coverage-track { display: flex; height: 16px; background: var(--soft); }
  .coverage-meta { display: flex; justify-content: space-between; gap: 8px;
                   margin-top: 4px; color: var(--muted); font-size: 11px; }
  .coverage-total { margin: 12px 0 0; color: var(--muted); font-size: 13px; }
  .coverage-row .count { text-align: right; }
  .contents { display: flex; gap: 10px 18px; align-items: baseline;
              flex-wrap: wrap; padding: 10px 0 9px; margin: 0 0 4px;
              border-bottom: 1px solid var(--rule); }
  .contents-label { color: var(--muted); font-family: ui-monospace,
                    "Cascadia Mono", monospace; font-size: 10px;
                    letter-spacing: .1em; text-transform: uppercase; }
  .contents ol { display: flex; flex-wrap: wrap; gap: 5px 16px; margin: 0;
                 padding: 0; list-style: none; }
  .contents a { color: var(--ink); text-decoration: underline;
                text-underline-offset: 3px;
                text-decoration-thickness: 1px; }
  .contents a:hover { text-decoration-thickness: 2px; }
  .bands { display: flex; flex-wrap: wrap; gap: 10px 16px; margin-top: 12px;
           color: var(--muted); font-size: 12px; }
  .band-key { display: inline-flex; align-items: center; gap: 6px; }
  .swatch { width: 14px; height: 8px; display: inline-block; }
  .swatch.good { background: var(--good); }
  .swatch.mid { background: var(--mid); }
  .swatch.bad { background: var(--bad); }
  .summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
             margin: 18px 0 16px; border-top: 2px solid var(--ink);
             border-bottom: 1px solid var(--rule); }
  .stat { min-width: 0; padding: 9px 12px 10px 0;
          border: 0; border-right: 1px solid var(--soft);
          background: transparent; }
  .stat:last-child { border-right: 0; }
  .stat span { display: block; color: var(--muted);
               font-family: ui-monospace, "Cascadia Mono", monospace;
               font-size: 10px; letter-spacing: .08em;
               text-transform: uppercase; }
  .stat b { display: block; margin-top: 3px; font-size: 22px;
            font-family: Georgia, "Times New Roman", serif;
            font-variant-numeric: tabular-nums; }
  .stat.wide { min-width: 0; }
  .section { margin-top: 34px; padding-top: 14px;
             border-top: 2px solid var(--ink); counter-increment: section; }
  .row { display: grid; grid-template-columns: 180px %dpx 1fr;
         gap: 12px; align-items: center; min-height: 36px;
         padding: 6px 0; border-bottom: 1px solid var(--soft); }
  .name { font-weight: 600; white-space: nowrap; overflow: hidden;
          text-overflow: ellipsis; }
  .best { margin-left: 6px; color: var(--good); font-size: 12px;
          letter-spacing: .05em; text-transform: uppercase; }
  .range-list { border-top: 1px solid var(--rule); }
  .range-row { display: grid; grid-template-columns: 180px 1fr; gap: 14px;
               align-items: center; padding: 10px 0;
               border-bottom: 1px solid var(--soft); }
  .range-body { min-width: 0; }
  .range-track { position: relative; height: 16px; background: var(--soft); }
  .range-band { position: absolute; top: 0; bottom: 0; background: var(--muted);
                min-width: 2px; }
  .range-tick { position: absolute; top: -3px; bottom: -3px; width: 2px;
                background: var(--ink); }
  .range-strong { position: absolute; top: -4px; bottom: -4px; width: 0;
                  border-left: 1px dashed var(--ink); }
  .range-labels { display: flex; justify-content: space-between; gap: 8px;
                  margin-top: 4px; color: var(--muted); font-size: 11px;
                  font-variant-numeric: tabular-nums; }
  .range-labels span:nth-child(2) { color: var(--ink); font-weight: 600; }
  .range-gap { grid-template-columns: 180px 1fr; }
  .table-wrap { overflow-x: auto; margin-top: 10px; }
  .table-wrap table { min-width: 520px; margin-top: 0; }
  .table-wrap:focus-visible { outline: 2px solid var(--ink);
                              outline-offset: 2px; }
  .track { width: %dpx; max-width: 100%%; height: %dpx; background: var(--soft);
           display: flex; }
  @media (max-width: 760px) {
    main { padding: 20px 18px; border: 0; }
    .masthead { padding: 10px 18px; }
    .cover { grid-template-columns: 1fr; gap: 14px; }
    .state-card { padding: 10px 12px; }
    .coverage-row { grid-template-columns: 104px 1fr 52px; gap: 8px; }
    h1 { font-size: 32px; }
    .headline { font-size: 16px; }
    .summary { grid-template-columns: 1fr 1fr; }
    .row { grid-template-columns: 104px 1fr 44px; gap: 8px; }
    .name { font-size: 13px; }
    .best { display: none; }
    .track { width: 100%%; }
    .track.gap span { font-size: 12px; }
    .range-row, .range-gap { grid-template-columns: 104px 1fr; gap: 8px; }
    .recent-row { grid-template-columns: 104px 1fr 64px; gap: 6px 8px; }
    .recent-row .name { grid-row: 1 / span 2; }
    .recent-side { grid-column: 2 / 4; }
  }
  @media (max-width: 480px) {
    main { padding: 18px 16px 22px; }
    .masthead { padding: 9px 16px; }
    .report-id { display: none; }
    .state-metric b { font-size: 32px; }
    .coverage-row { grid-template-columns: 1fr 48px; gap: 4px 8px; }
    .coverage-row .name { grid-column: 1 / -1; white-space: normal; }
    .coverage-row .coverage-body { grid-column: 1; }
    .coverage-row .count { grid-column: 2; grid-row: 2; text-align: right; }
    h1 { font-size: 32px; }
    .lede { font-size: 15px; }
    .headline { font-size: 16px; padding-left: 10px; }
    .summary { grid-template-columns: 1fr 1fr; margin: 14px 0; }
    .stat { padding: 8px 8px 9px 0; }
    .stat b { font-size: 17px; }
    .stat span { font-size: 9px; }
    .row { grid-template-columns: 1fr 48px; gap: 4px 8px; }
    .row .name { grid-column: 1 / -1; white-space: normal; }
    .row .track { grid-column: 1; width: 100%%; }
    .row .count { grid-column: 2; grid-row: 2; text-align: right; }
    .range-row, .range-gap { grid-template-columns: 1fr; gap: 4px; }
    .recent-row { grid-template-columns: 1fr 72px; gap: 4px 8px; }
    .recent-row .name { grid-column: 1 / -1; grid-row: auto; }
    .recent-bars { grid-column: 1; }
    .streak-strip { grid-column: 1; }
    .recent-mean { grid-column: 2; grid-row: 2; text-align: right; }
    .recent-mean b { font-size: 22px; }
    .recent-mean span { font-size: 9px; letter-spacing: .02em; }
    .recent-side { grid-column: 1 / -1; }
    .range-labels { font-size: 10px; }
    .contents ol { gap: 4px 12px; }
    .table-wrap { overflow: visible; }
    .table-wrap table { min-width: 0; }
    .record-table thead, .ledger thead { display: none; }
    .record-table caption, .ledger caption { display: block; width: 100%%;
                                             padding-bottom: 4px; }
    .record-table, .ledger, .record-table tbody, .ledger tbody,
    .record-table tr, .ledger tr, .record-table th, .ledger th,
    .record-table td, .ledger td { display: block; width: 100%%; }
    .record-table tr, .ledger tr { padding: 7px 0;
                                   border-bottom: 1px solid var(--soft); }
    .record-table th, .ledger th { padding: 0 0 2px; border: 0;
                                   font-size: 13px; }
    .record-table td, .ledger td { padding: 0 12px 0 0; border: 0;
                                   display: inline-block; width: auto;
                                   font-size: 13px; }
    .record-table td::before, .ledger td::before {
      color: var(--muted); font-size: 9px; letter-spacing: .06em;
      text-transform: uppercase; margin-right: 3px; }
    .record-table td:nth-of-type(1)::before { content: "W "; }
    .record-table td:nth-of-type(2)::before { content: "D "; }
    .record-table td:nth-of-type(3)::before { content: "L "; }
    .record-table td:nth-of-type(4)::before { content: "Goals "; }
    .ledger td:nth-of-type(1)::before { content: "Session "; }
    .ledger td:nth-of-type(2)::before { content: "Score "; }
    .ledger td:nth-of-type(3)::before { content: "Band "; }
    .foot { display: block; }
    .foot-note { margin-top: 4px; }
  }
  .track.gap { background: var(--panel); border: 1px dashed var(--muted);
               align-items: center; justify-content: center; }
  .track.gap span { color: var(--muted); font-size: 12px; }
  .bar { height: %dpx; display: block; }
  .good { background: var(--good); }
  .mid { background: var(--mid); }
  .bad { background: var(--bad); }
  .count { color: #222222; white-space: nowrap; font-weight: 600;
           font-variant-numeric: tabular-nums; }
  .empty { padding: 14px; border: 1px dashed var(--muted); }
  h2 { font-family: Georgia, "Times New Roman", serif;
       font-size: 25px; line-height: 1.2; font-weight: 700;
       margin: 0 0 6px; }
  .section h2::before { content: counter(section, decimal-leading-zero) " / ";
                        font-family: ui-monospace, "Cascadia Mono", monospace;
                        font-size: 12px; font-weight: 400; color: var(--muted);
                        letter-spacing: .06em; }
  .ret-list { border-top: 1px solid var(--rule); }
  .ret-row { display: grid; grid-template-columns: 190px 1fr; gap: 12px;
             align-items: center; padding: 8px 0;
             border-bottom: 1px solid var(--soft); }
  .ret-row.spread-row { grid-template-columns: 190px 1fr 64px; }
  .ret-row.spread-row .count { text-align: right; }
  .ret-row.floor-row { grid-template-columns: 190px 1fr 52px 112px; }
  .ret-row.trend-row { grid-template-columns: 190px 150px 90px 1fr; }
  .trend-value { display: flex; align-items: baseline; gap: 7px; }
  .trend-value b { font-family: Georgia, "Times New Roman", serif;
                   font-size: 22px; font-variant-numeric: tabular-nums; }
  .trend-value span { color: var(--muted); font-size: 12px; }
  .trend-tag { display: inline-block; padding: 3px 7px; border: 1px solid;
               font-size: 12px; font-weight: 600; text-transform: uppercase;
               letter-spacing: .04em; }
  .trend-tag.rising { color: var(--good); border-color: var(--good); }
  .trend-tag.falling { color: var(--bad); border-color: var(--bad); }
  .trend-tag.flat { color: var(--mid); border-color: var(--mid); }
  .trend-fit { color: var(--muted); font-size: 12px; }
  .ret-pairs { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .ret-pairs.median-one { grid-template-columns: minmax(0, 320px); }
  .ret-pairs.recovery-one { grid-template-columns: minmax(0, 320px) auto; }
  .rec-count { color: var(--muted); font-size: 12px; white-space: nowrap; }
  .ret-cell { display: grid; grid-template-columns: 54px 1fr 46px; gap: 8px;
              align-items: center; min-height: 24px; }
  .ret-label { color: var(--muted); font-size: 12px; text-transform: uppercase;
               letter-spacing: .04em; }
  .ret-track { height: 16px; background: var(--soft); display: flex; }
  .ret-cell b { color: #222222; font-variant-numeric: tabular-nums; }
  .ret-gap { color: var(--muted); font-size: 12px; border: 1px dashed var(--muted);
             padding: 5px 8px; }
  .dist-list { border-top: 1px solid var(--rule); }
  .dist-row { display: grid; grid-template-columns: 140px 1fr 82px; gap: 10px;
              align-items: center; padding: 7px 0;
              border-bottom: 1px solid var(--soft); }
  .dist-track { display: flex; min-height: 24px; background: var(--soft); }
  .dist-part { display: grid; place-items: center; color: #ffffff;
               font-size: 12px; font-variant-numeric: tabular-nums;
               border-right: 1px solid #ffffff; }
  .dist-part.low { background: var(--bad); }
  .dist-part.mid { background: var(--mid); }
  .dist-part.high { background: var(--good); }
  .dist-row .count { text-align: right; }
  .time-list { border-top: 1px solid var(--rule); }
  .time-row { display: grid; grid-template-columns: 190px 1fr 82px; gap: 12px;
              align-items: center; padding: 10px 0;
              border-bottom: 1px solid var(--soft); }
  .time-plot { min-width: 0; overflow: hidden; }
  .spark { width: 100%%; height: 96px; display: block; overflow: hidden;
           background: #faf7ef; border-bottom: 1px solid var(--rule); }
  .spark-axis { stroke: var(--rule); stroke-width: 1; }
  .spark-bar.good { fill: var(--good); }
  .spark-bar.mid { fill: var(--mid); }
  .spark-bar.bad { fill: var(--bad); }
  .spark-fit { stroke: var(--ink); stroke-width: 2; stroke-dasharray: 6 4;
               fill: none; vector-effect: non-scaling-stroke; }
  .spark-gap { fill: none; stroke: var(--muted); stroke-width: 1;
               stroke-dasharray: 2 2; vector-effect: non-scaling-stroke; }
  .time-row .count { text-align: right; }
  .record-list { border-top: 1px solid var(--rule); }
  .record-row { display: grid; grid-template-columns: 190px 1fr 150px 150px;
                gap: 12px; align-items: center; padding: 8px 0;
                border-bottom: 1px solid var(--soft); }
  .record-track { display: flex; min-height: 22px; background: var(--soft); }
  .record-seg { display: block; height: 22px;
                border-right: 1px solid var(--panel); }
  .record-seg.win { background: var(--good); }
  .record-seg.draw { background: var(--mid); }
  .record-seg.loss { background: var(--bad); }
  .record-text { font-variant-numeric: tabular-nums; font-weight: 600; }
  .record-goals { color: var(--muted); font-size: 12px; }
  .record-gap { color: var(--muted); font-size: 12px;
                border: 1px dashed var(--muted); padding: 5px 8px;
                grid-column: 2 / 5; }
  .record-table { width: 100%%; border-collapse: collapse; margin-top: 10px;
                  font-size: 14px; }
  .record-table caption { text-align: left; color: var(--muted);
                          padding: 0 0 6px; }
  .record-table th, .record-table td { text-align: left; padding: 6px 8px;
                                       border-bottom: 1px solid var(--soft); }
  .record-table thead th { background: var(--paper);
                           border-bottom: 1px solid var(--rule); }
  .record-table tbody th { font-weight: 600; }
  .record-table td:nth-child(2), .record-table td:nth-child(3),
  .record-table td:nth-child(4) { font-variant-numeric: tabular-nums; }
  .ledger { width: 100%%; border-collapse: collapse; margin-top: 8px;
            font-size: 14px; }
  .ledger caption { text-align: left; color: var(--muted); padding: 0 0 6px; }
  .ledger th, .ledger td { text-align: left; padding: 7px 8px;
                           border-bottom: 1px solid var(--soft); }
  .ledger thead th { background: var(--paper); border-bottom: 1px solid var(--rule); }
  .ledger tbody th { font-weight: 600; }
  .ledger td:nth-child(2) { font-variant-numeric: tabular-nums; }
  .ledger td:nth-child(3) { font-variant-numeric: tabular-nums; font-weight: 600; }
  .foot { margin-top: 30px; padding-top: 10px;
          border-top: 2px solid var(--ink); display: flex;
          justify-content: space-between; gap: 12px; flex-wrap: wrap;
          align-items: baseline; }
  .credit { margin: 0; color: var(--muted);
            font-family: ui-monospace, "Cascadia Mono", monospace;
            font-size: 12px; }
  .foot-note { margin: 0; color: var(--muted); font-size: 12px; }
  .skip { position: absolute; left: -9999px; top: 0; background: #ffffff;
          color: var(--ink); padding: 8px 10px; }
  .skip:focus { left: 8px; outline: 2px solid var(--ink); outline-offset: 2px; }
  a:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
  @media (max-width: 700px) {
    .dist-row { grid-template-columns: 104px 1fr 64px; gap: 7px; }
    .time-row { grid-template-columns: 80px 1fr 64px; gap: 6px; }
    .time-row .count { font-size: 12px; }
    .spark { height: 80px; }
    .ret-row { grid-template-columns: 104px 1fr; gap: 8px; }
    .ret-row.spread-row { grid-template-columns: 104px 1fr 44px; }
    .ret-row.floor-row { grid-template-columns: 104px 1fr 44px; }
    .ret-row.trend-row { grid-template-columns: 104px 1fr; }
    .ret-row.trend-row .name { grid-row: 1 / span 3; }
    .trend-value, .trend-tag, .trend-fit { grid-column: 2; }
    .trend-tag { justify-self: start; }
    .ret-row.floor-row .rec-count { grid-column: 2 / 4; padding-left: 0; }
    .ret-pairs { grid-template-columns: 1fr; gap: 4px; }
    .ret-pairs.recovery-one { grid-template-columns: 1fr; }
    .ret-cell { grid-template-columns: 48px 1fr 42px; gap: 5px; }
    .rec-count { padding-left: 56px; }
    .record-row { grid-template-columns: 104px 1fr; gap: 6px; }
    .record-text, .record-goals { grid-column: 2; }
    .record-gap { grid-column: 2; }
  }
  @media print {
    html, body { background: #ffffff; }
    main { border: 0; max-width: none; }
    .skip, .contents { display: none; }
  }
  /* Flat hover and press on the controls, with a short colour fade. The
     motion stops when the system asks for less. */
  .contents a, summary, .skip { transition: color .16s ease, transform .16s ease; }
  .contents a:hover, summary:hover { color: var(--good); }
  .contents a:active, summary:active { transform: translateY(1px); }
  summary:focus-visible, .contents a:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition: none !important; animation: none !important; }
    .contents a:active, summary:active { transform: none; }
  }
</style>
</head>
<body>
%s
<header class="masthead">
<span class="brand">PYLA / PLAYSTYLE REPORT</span>
<span class="byline">made by ezur</span>
</header>
<main>
<header class="top">
<div class="cover">
<div class="cover-copy">
<div class="topline"><span class="kicker">Brawl Ball · paper only</span>
<span class="report-id">Playstyle report / 58</span></div>
<h1>%s</h1>
<p class="lede">One flat bar per playstyle. Higher is better. The main bar is
 the worst session score from 0 to 100 on the same logs. The cover says how
 many saved sessions have a score.</p>
%s
</div>
<aside class="state-card" aria-label="Report state">
<div class="state-kicker">Report state</div>
%s
</aside>
</div>
<div class="bands" role="group" aria-label="Score bands">
<span class="band-key"><span class="swatch bad"></span>under 40 weak</span>
<span class="band-key"><span class="swatch mid"></span>40 to 69 middle</span>
<span class="band-key"><span class="swatch good"></span>70 and up strong</span>
</div>
</header>
%s
%s
%s
<footer class="foot">
<p class="credit">made by ezur</p>
<p class="foot-note">Reads saved match logs. No game client, no live play.</p>
</footer>
</main>
</body>
</html>
""" % (escape(title), TRACK_PX, TRACK_PX, BAR_HEIGHT, BAR_HEIGHT,
       skip, escape(title), headline_html, state_html, summary_html, contents,
       sections)


def write(path, rows, title="Worst session by playstyle"):
    """Write the chart and return the path.

    The page goes to a temporary name and is moved into place, so a reader
    never opens half a chart after a crash or a full disk.
    """
    text = render(rows, title)
    temporary = path + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return path
