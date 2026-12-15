"""Flat bar chart of the per-scenario movement counts.

The chart reads the rows `check_env.py` already prints, so a bar cannot
disagree with its MOVEMENT line. It writes one HTML file: no script, no
images, no gradients. Each scenario gets one 600 px track split into moved,
allowed hold and refused hold.

A scenario with no MOVEMENT line gets a visible gap. It never gets a zero bar,
because a bar of length zero claims the scenario ran and held nothing.
"""
import json
import os
import re
from html import escape

from . import bundled_playstyle

TRACK_PX = 600
BAR_HEIGHT = 18
COLORS = {
    "moved": "#2f8f5b",
    "allowed": "#8a958d",
    "refused": "#c0452f",
}


def geometry(frames, still, allowed, track=TRACK_PX):
    """Widths in pixels for one row, or None when there is no row.

    `still` counts frames with no movement. `allowed` counts the held frames
    the engine allowed (the scenarios that answer None). The rest of the held
    frames are refused, which is a stall. The three widths always add up to
    the track, so rounding never draws a bar past its end.

    No frame count means no measurement: the caller draws a gap. A zero-width
    bar plus "0 of 0 frames held" reads as a measured zero, which is a lie.
    """
    if frames is None:
        return None
    frames = int(frames)
    still = int(still or 0)
    allowed = int(allowed or 0)
    if frames <= 0:
        return None
    still = max(0, min(still, frames))
    allowed = max(0, min(allowed, still))
    moved = frames - still
    moved_px = int(track * moved / frames)
    allowed_px = int(track * allowed / frames)
    refused_px = track - moved_px - allowed_px
    return {
        "track": track,
        "moved": moved_px,
        "allowed": allowed_px,
        "refused": refused_px,
    }


def parse_movement_rows(lines, scenarios):
    """Chart rows from printed MOVEMENT lines, one slot per scenario.

    `lines` is the report text or a list of its lines. A scenario with no
    matching line becomes `(name, None, None, None)`, which `render` draws as
    a gap. A line for an unknown scenario is ignored: it cannot own a slot.
    """
    if isinstance(lines, str):
        lines = lines.splitlines()
    pattern = re.compile(
        r"^MOVEMENT (?P<name>.+?): (?P<still>\d+) held "
        r"\((?P<allowed>\d+) allowed, \d+ refused\) of (?P<frames>\d+) frames\.$"
    )
    found = {}
    for line in lines:
        match = pattern.match(line.strip())
        if not match:
            continue
        found[match.group("name")] = (
            int(match.group("frames")),
            int(match.group("still")),
            int(match.group("allowed")),
        )
    rows = []
    for name in scenarios:
        if name in found:
            frames, still, allowed = found[name]
            rows.append((name, frames, still, allowed))
        else:
            rows.append((name, None, None, None))
    return rows


def _row_html(name, frames, still=None, allowed=None):
    bar = geometry(frames, still, allowed)
    if bar is None:
        # A missing row is a full-width gap with a dashed edge. The row stays
        # in the list, so the reader sees that the measurement is absent.
        note = "no MOVEMENT row" if frames is None else "no frames"
        return (
            '<div class="row missing">'
            '<div class="name">%s</div>'
            '<div class="track gap"><span>%s</span></div>'
            '<div class="count">%s</div>'
            "</div>"
        ) % (escape(str(name)), note, note)
    # Widths are percentages, not pixels: the same bar fits the 600 px track
    # and the 360 px phone without pushing the page sideways.
    total = bar["moved"] + bar["allowed"] + bar["refused"] or 1
    segments = "".join(
        '<span class="seg %s" style="width:%g%%"></span>'
        % (kind, round(100.0 * bar[kind] / total, 4))
        for kind in ("moved", "allowed", "refused")
        if bar[kind] > 0
    )
    if not segments:
        segments = '<span class="empty"></span>'
    still = int(still or 0)
    allowed = int(allowed or 0)
    label = "%d of %d frames held (%d allowed, %d refused)" % (
        still, frames, allowed, still - allowed)
    return (
        '<div class="row">'
        '<div class="name">%s</div>'
        '<div class="track">%s</div>'
        '<div class="count">%s</div>'
        "</div>"
    ) % (escape(str(name)), segments, escape(label))


def summary(rows):
    """Totals and the worst refused hold for the chart header.

    A missing row is not a zero: it counts as missing and stays out of the
    frame totals. The worst row is the one with the most refused frames, so a
    long stall is named even when another row is shorter.
    """
    totals = {"scenarios": 0, "frames": 0, "moved": 0, "allowed": 0,
              "refused": 0, "missing": 0, "worst": None}
    worst_name = None
    worst_refused = 0
    for name, frames, still, allowed in rows:
        totals["scenarios"] += 1
        if frames is None:
            totals["missing"] += 1
            continue
        frames = int(frames)
        still = max(0, min(int(still or 0), frames))
        allowed = max(0, min(int(allowed or 0), still))
        refused = still - allowed
        totals["frames"] += frames
        totals["moved"] += frames - still
        totals["allowed"] += allowed
        totals["refused"] += refused
        if refused > worst_refused:
            worst_name = str(name)
            worst_refused = refused
    totals["worst"] = (worst_name, worst_refused) if worst_name else None
    return totals


def _summary_html(rows):
    data = summary(rows)
    worst = "none" if data["worst"] is None else "%s (%d)" % data["worst"]
    return (
        '<div class="summary">'
        '<div class="stat"><span>scenarios</span><b>%d</b></div>'
        '<div class="stat"><span>frames</span><b>%d</b></div>'
        '<div class="stat"><span>moved</span><b>%d</b></div>'
        '<div class="stat"><span>held, allowed</span><b>%d</b></div>'
        '<div class="stat"><span>held, refused</span><b>%d</b></div>'
        '<div class="stat"><span>missing rows</span><b>%d</b></div>'
        '<div class="stat wide"><span>worst refused hold</span><b>%s</b></div>'
        '</div>'
    ) % (data["scenarios"], data["frames"], data["moved"], data["allowed"],
         data["refused"], data["missing"], escape(worst))


def _table_html(rows):
    """A plain table of the same rows, closed by default."""
    if not rows:
        return ""
    lines = []
    for name, frames, still, allowed in rows:
        label = escape(str(name))
        if frames is None:
            lines.append(
                '<tr><td>%s</td><td colspan="4">no MOVEMENT row</td>'
                '<td>missing</td></tr>' % label
            )
            continue
        still = int(still or 0)
        allowed = int(allowed or 0)
        refused = max(0, still - allowed)
        lines.append(
            '<tr><td>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%d</td>'
            '<td>%s</td></tr>'
            % (label, frames, frames - still, allowed, refused,
               "stall" if refused else "ok")
        )
    return (
        '<details class="data-table">'
        '<summary>table view</summary>'
        '<table><thead><tr><th>scenario</th><th>frames</th><th>moved</th>'
        '<th>allowed</th><th>refused</th><th>result</th></tr></thead>'
        '<tbody>%s</tbody></table></details>' % "\n".join(lines)
    )


def version_info(path=None):
    """The running version and the bundled playstyle, or an empty dict."""
    if path:
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) and data.get("version") else {}
    from .. import __version__
    info = {
        "version": __version__,
        "changelog": "https://github.com/ezurinho/vanta/blob/main/docs/RELEASES.md",
        "releases": "https://github.com/ezurinho/vanta/releases",
    }
    try:
        with open(bundled_playstyle(), encoding="utf-8") as fh:
            header = json.loads(fh.readline())
        name = str(header.get("name") or "")
        info["playstyle"] = "ball_hawk" if "ball hawk" in name.lower() else (name or "playstyle")
        found = re.search(r"v(\d+(?:\.\d+)*)", name)
        info["playstyle_version"] = str(header.get("version") or (found.group(1) if found else "?"))
    except (OSError, ValueError):
        pass
    return info


def _version_html(info=None):
    """One lowercase line with the version, playstyle and changelog link."""
    info = info if info is not None else version_info()
    if not info:
        return ""
    parts = ["vanta harness v" + escape(str(info.get("version", "")))]
    if info.get("playstyle"):
        parts.append("%s v%s" % (escape(str(info["playstyle"])),
                                 escape(str(info.get("playstyle_version", "")))))
    links = []
    for key, label in (("changelog", "changelog"), ("releases", "releases")):
        url = str(info.get(key) or "")
        if url.startswith("https://"):
            links.append('<a href="%s" target="_blank" rel="noreferrer">%s</a>'
                         % (escape(url), label))
    tail = " · ".join(parts + links)
    return '<footer class="meta">%s</footer>' % tail



def _status_html(rows):
    data = summary(rows)
    if not data["scenarios"]:
        return (
            '<div class="status no-data" role="status"><b>No data</b>'
            '<span>No MOVEMENT row yet. Run the scenario check.</span></div>'
        )
    if data["missing"]:
        return (
            '<div class="status partial" role="status"><b>Partial data</b>'
            '<span>%d %s %s no MOVEMENT row. Run the check again with all '
            '29 scenarios.</span></div>'
            % (data["missing"],
               "scenario" if data["missing"] == 1 else "scenarios",
               "has" if data["missing"] == 1 else "have")
        )
    return (
        '<div class="status ready" role="status"><b>Report ready</b>'
        '<span>%d %s, %d frames.</span></div>'
        % (data["scenarios"],
           "scenario" if data["scenarios"] == 1 else "scenarios",
           data["frames"])
    )


def render(rows, title="Movement by scenario"):
    """One HTML page from (name, frames, still, allowed) rows."""
    body = "\n".join(_row_html(*row) for row in rows)
    stats = _summary_html(rows)
    status = _status_html(rows)
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark light">
<title>%s</title>
<script>
  try {
    if (localStorage.getItem("pyla-theme") === "light") {
      document.documentElement.dataset.theme = "light";
    }
  } catch (error) {}
</script>
<style>
  :root { color-scheme: dark;
          --paper: #0c0e11; --panel: #12151a; --ink: #e9e6df;
          --muted: #a4a9b1; --rule: #2b313a; --soft: #1b2027;
          --wash: #161a20; --good: #6ecb97; --mid: #e2b25c;
          --bad: #ef8271; --bar: #090b0e; --bar-ink: #cfcac0;
          --warn-wash: #211b10; --bad-wash: #241313; }
  :root[data-theme="light"] { color-scheme: light;
          --paper: #f2eee4; --panel: #fffdf8; --ink: #12110f;
          --muted: #5b554a; --rule: #c9c1b1; --soft: #e8e1d2;
          --wash: #f8f4ea; --good: #17603a; --mid: #7d4c00;
          --bad: #9d2f24; --bar: #12110f; --bar-ink: #f2eee4;
          --warn-wash: #fdf6e8; --bad-wash: #fbf1ee; }
  * { box-sizing: border-box; }
  html { background: var(--paper); }
  body { background: var(--paper); color: var(--ink); margin: 0;
         font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
  .masthead { background: var(--bar); color: var(--bar-ink); display: flex;
              justify-content: space-between; align-items: center;
              gap: 12px; flex-wrap: wrap;
              padding: 12px 30px; border-bottom: 3px solid var(--good);
              font-family: ui-monospace, "Cascadia Mono", monospace;
              font-size: 11px; letter-spacing: .1em; text-transform: lowercase; }
  .masthead .byline { color: var(--rule); }
  .theme-toggle { font: inherit; letter-spacing: .08em; color: var(--bar-ink);
                  background: transparent; border: 1px solid var(--rule);
                  padding: 4px 9px; cursor: pointer;
                  transition: opacity 160ms ease, transform 160ms ease; }
  .theme-toggle:hover { transform: translateY(-1px); }
  .theme-toggle:active { transform: translateY(0); opacity: .85; }
  main { max-width: 1080px; margin: 0 auto; padding: 30px 44px 28px;
         background: var(--panel); border-left: 1px solid var(--rule);
         border-right: 1px solid var(--rule); }
  .top { border-bottom: 3px solid var(--ink); padding-bottom: 18px; }
  .cover { display: grid; grid-template-columns: minmax(0, 1fr) 250px;
           gap: 24px; align-items: start; }
  .state-card { border: 2px solid var(--ink); padding: 12px 14px;
                background: var(--wash); }
  .state-kicker, .kicker { color: var(--muted); font-family: ui-monospace,
                           "Cascadia Mono", monospace; font-size: 10px;
                           letter-spacing: .1em; text-transform: lowercase; }
  .status { display: flex; gap: 6px 12px; align-items: baseline;
            flex-wrap: wrap; margin: 8px 0 2px; padding: 8px 10px;
            border: 1px solid var(--rule); background: var(--wash);
            font-size: 13px; }
  .status b { font-family: ui-monospace, "Cascadia Mono", monospace;
              font-size: 10px; letter-spacing: .1em; text-transform: lowercase; }
  .status span { color: var(--muted); }
  .status.ready b { color: var(--good); }
  .status.partial { border-color: var(--mid); background: var(--warn-wash); }
  .status.partial b { color: var(--mid); }
  .status.no-data { border-color: var(--bad); background: var(--bad-wash); }
  .status.no-data b { color: var(--bad); }
  h1 { font-family: Georgia, "Times New Roman", serif;
       font-size: clamp(32px, 5vw, 48px); line-height: 1.04;
       font-weight: 700; letter-spacing: -.02em; margin: 8px 0 10px; }
  .lede { max-width: 70ch; color: var(--muted); margin: 0; }
  .summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
             margin: 18px 0 16px; border-top: 1px solid var(--ink);
             border-bottom: 1px solid var(--rule); }
  .stat { min-width: 0; padding: 9px 12px 10px 0;
          border-right: 1px solid var(--soft); }
  .stat:last-child { border-right: 0; }
  .stat span { display: block; color: var(--muted);
               font-family: ui-monospace, "Cascadia Mono", monospace;
               font-size: 10px; letter-spacing: .08em; text-transform: lowercase; }
  .stat b { display: block; margin-top: 3px; font-size: 20px;
            font-variant-numeric: tabular-nums; }
  .legend { margin: 0 0 16px; color: var(--muted); font-size: 12px; }
  .key { display: inline-block; width: 12px; height: 12px; margin: 0 6px 0 16px;
         vertical-align: -1px; }
  .gapkey { background: var(--panel); border: 1px dashed var(--muted);
            box-sizing: border-box; }
  .key:first-child { margin-left: 0; }
  .row { display: grid; grid-template-columns: 190px %dpx 1fr;
         gap: 12px; align-items: center; min-height: %dpx;
         padding: 6px 0; border-bottom: 1px solid var(--soft); }
  .name { font-weight: 600; white-space: nowrap; overflow: hidden;
          text-overflow: ellipsis; }
  .track { width: %dpx; max-width: 100%%; height: %dpx; background: var(--soft);
           display: flex; }
  .track.gap { background: var(--panel); border: 1px dashed var(--muted);
               box-sizing: border-box; align-items: center;
               justify-content: center; }
  .track.gap span { color: var(--muted); font-size: 12px; }
  .seg { height: %dpx; display: block; }
  .empty { width: 0; }
  .moved { background: %s; }
  .allowed { background: %s; }
  .refused { background: %s; }
  .count { color: var(--muted); white-space: nowrap; font-size: 12px; }
  .data-table { margin: 22px 0 0; }
  .data-table summary { cursor: pointer; color: var(--muted); font-weight: 500; }
  .data-table table { width: 100%%; margin-top: 8px; border-collapse: collapse;
                      font-size: 13px; }
  .data-table th, .data-table td { text-align: left; padding: 6px 8px;
                                   border-bottom: 1px solid var(--soft);
                                   font-variant-numeric: tabular-nums; }
  .data-table th { color: var(--muted); font-weight: 600; }
  .meta { margin-top: 22px; padding-top: 12px; border-top: 1px solid var(--soft);
          color: var(--muted); font-size: 12px; line-height: 1.6; }
  .meta a { color: var(--good); text-decoration: none; }
  .meta a:hover { text-decoration: underline; }

  .foot { margin-top: 30px; padding-top: 10px; border-top: 2px solid var(--ink);
          display: flex; justify-content: space-between; gap: 12px;
          flex-wrap: wrap; align-items: baseline; }
  .credit, .foot-note { margin: 0; color: var(--muted);
                        font-family: ui-monospace, "Cascadia Mono", monospace;
                        font-size: 12px; }
  .skip { position: absolute; left: -9999px; top: 0; background: var(--panel);
          color: var(--ink); padding: 8px 10px; }
  .skip:focus { left: 8px; outline: 2px solid var(--ink); outline-offset: 2px; }
  a:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
  @media (max-width: 760px) {
    main { padding: 20px 18px; border: 0; }
    .masthead { padding: 10px 18px; }
    .cover { grid-template-columns: 1fr; gap: 14px; }
    .state-card { padding: 10px 12px; }
    .row { grid-template-columns: 104px 1fr; gap: 4px 10px; }
    .row .track { grid-column: 1 / -1; grid-row: 2; }
    .row .count { grid-column: 1 / -1; grid-row: 3; }
    .summary { grid-template-columns: 1fr 1fr; }
  }
  @media (max-width: 480px) {
    main { padding: 18px 16px 22px; }
    .masthead { padding: 9px 16px; }
    h1 { font-size: 30px; }
    .row .name { grid-column: 1 / -1; white-space: normal; }
    .row { grid-template-columns: 1fr; }
    .row .track { grid-column: 1; grid-row: auto; width: 100%%; }
    .row .count { grid-column: 1; grid-row: auto; text-align: left;
                  white-space: normal; }
  }
  @media print {
    :root, :root[data-theme="light"] { color-scheme: light;
          --paper: #ffffff; --panel: #ffffff; --ink: #12110f;
          --muted: #5b554a; --rule: #c9c1b1; --soft: #e8e1d2;
          --wash: #f8f4ea; --good: #17603a; --mid: #7d4c00;
          --bad: #9d2f24; --bar: #12110f; --bar-ink: #f2eee4;
          --warn-wash: #fdf6e8; --bad-wash: #fbf1ee; }
    html, body { background: #ffffff; }
    main { border: 0; max-width: none; }
    .skip, .theme-toggle { display: none; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition: none !important; animation: none !important; }
    .theme-toggle:hover, .theme-toggle:active { transform: none; }
  }
</style>
</head>
<body>
<a class="skip" href="#scenarios">Skip to scenario bars</a>
<header class="masthead">
<span class="brand">pyla / movement report</span>
<span class="byline">made by ezur</span>
<button class="theme-toggle" id="theme" type="button"
        aria-pressed="true" title="switch between the dark and light themes">light theme</button>
</header>
<main>
<header class="top">
<div class="cover">
<div class="cover-copy">
<div class="kicker">Every scenario, one flat bar</div>
<h1>%s</h1>
<p class="lede">The bar is the frame count. Green moved, grey held on purpose,
red held when it should have moved. A dashed gap means the MOVEMENT row is
missing, not that the count is zero.</p>
</div>
<aside class="state-card" aria-label="Report state">
<div class="state-kicker">Report state</div>
%s
</aside>
</div>
</header>
%s
<div class="legend" id="scenarios">
  <span class="key" style="background:%s"></span>moved
  <span class="key" style="background:%s"></span>held, allowed
  <span class="key" style="background:%s"></span>held, refused
  <span class="key gapkey"></span>missing row
</div>
%s
%s
<footer class="foot">
<p class="credit">made by ezur</p>
<p class="foot-note">Reads the check output. No game client, no live play.</p>
</footer>
%s
</main>
<script>
  (() => {
    const root = document.documentElement;
    const button = document.getElementById("theme");
    if (!button) return;
    const label = () => {
      const light = root.dataset.theme === "light";
      button.textContent = light ? "dark theme" : "light theme";
      button.setAttribute("aria-pressed", String(light));
    };
    button.addEventListener("click", () => {
      const light = root.dataset.theme === "light";
      if (light) {
        delete root.dataset.theme;
      } else {
        root.dataset.theme = "light";
      }
      try {
        localStorage.setItem("pyla-theme", light ? "dark" : "light");
      } catch (error) {}
      label();
    });
    label();
  })();
</script>
</body>
</html>
""" % (
        escape(title), TRACK_PX, BAR_HEIGHT + 8, TRACK_PX, BAR_HEIGHT,
        BAR_HEIGHT, COLORS["moved"], COLORS["allowed"], COLORS["refused"],
        escape(title), status, stats,
        COLORS["moved"], COLORS["allowed"], COLORS["refused"], body,
        _table_html(rows), _version_html())


def write(path, rows, title="Movement by scenario"):
    """Write the page and return the path.

    The bytes go to a temporary name and are moved over the target, so a
    crash or a full disk leaves the previous chart instead of half a page.
    An in-place `open(path, "w")` truncates the old file before the new one
    is complete.
    """
    temporary = path + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as fh:
            fh.write(render(rows, title))
        os.replace(temporary, path)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return path
