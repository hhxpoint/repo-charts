#!/usr/bin/env python3
"""Refresh the hand-drawn project chart for the repository in the current directory.

Usage: python render_chart.py --kind line|bars
Exit code 0 whether or not the chart changed.
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

W, H = 950, 685
PLOT_L, PLOT_R, PLOT_T, PLOT_B = 90, 858, 93, 559
INK = "#1b1f24"
ORANGE = "#dd4526"
GREEN = "#2ea44f"
FONT = ["Segoe UI", "Arial", "sans-serif"]
TITLE_Y = 52
XLABEL_Y = 606
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
CHART_SUBJECTS = (
    "docs: refresh project chart",
    "docs: add hand-drawn",
    "docs: place project chart",
    "ci: refresh project chart",
)
CHART_FILES = {
    "assets/commit-history.svg",
    "assets/project-composition.svg",
    "assets/chart-meta.json",
    ".github/workflows/chart.yml",
}

plt.rcParams["svg.fonttype"] = "path"
plt.rcParams["font.family"] = FONT

TYPE_MAP = {
    ".py": "Python", ".ipynb": "Jupyter", ".ts": "TypeScript", ".tsx": "TSX",
    ".js": "JavaScript", ".jsx": "JSX", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".vue": "Vue", ".svelte": "Svelte", ".astro": "Astro", ".ejs": "EJS",
    ".html": "HTML", ".css": "CSS", ".scss": "SCSS", ".wxss": "WXSS", ".wxml": "WXML",
    ".md": "Markdown", ".mdx": "MDX", ".txt": "Text", ".rst": "RST", ".tex": "TeX",
    ".json": "JSON", ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".xml": "XML",
    ".csv": "CSV", ".sql": "SQL", ".java": "Java", ".kt": "Kotlin",
    ".cpp": "C/C++", ".cc": "C/C++", ".cxx": "C/C++", ".h": "C/C++", ".hpp": "C/C++",
    ".hh": "C/C++", ".c": "C/C++", ".cs": "C#", ".go": "Go", ".rs": "Rust",
    ".rb": "Ruby", ".php": "PHP", ".swift": "Swift", ".gd": "GDScript",
    ".lua": "Lua", ".asm": "Assembly", ".lst": "Listing", ".sh": "Shell",
    ".ps1": "PowerShell", ".bat": "Batch", ".cmd": "Batch",
    ".exe": "Binaries", ".class": "Binaries", ".jar": "Binaries", ".dll": "Binaries",
    ".zip": "Archives", ".tar": "Archives", ".gz": "Archives", ".7z": "Archives",
    ".png": "Images", ".jpg": "Images", ".jpeg": "Images", ".webp": "Images",
    ".gif": "Images", ".svg": "Images", ".ico": "Images",
    ".pdf": "Documents", ".docx": "Documents", ".pptx": "Documents", ".xlsx": "Documents",
    ".drawio": "Draw.io", ".bcmap": "Font maps", ".plist": "Plist", ".iml": "IDEA",
    ".lock": "Lockfiles", ".mod": "Go modules", ".sum": "Go modules",
}


def git(*args):
    return subprocess.run(["git", "-c", "core.quotepath=false", *args],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True).stdout


# --------------------------------------------------------------------------- geometry
def _nice_step(raw):
    if raw <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if m * exp >= raw:
            return m * exp
    return 10 * exp


def _fmt(v):
    if v >= 1_000_000:
        s = f"{v / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return s + "M"
    if v >= 10_000:
        return f"{v / 1000:.0f}K"
    if v >= 1000:
        s = f"{v / 1000:.2f}".rstrip("0").rstrip(".")
        return s + "K"
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v))}"
    return f"{v:.1f}"


def _rough(ax, xs, ys, color, lw, scale=1.4, length=35, randomness=2, zorder=3, cap="round"):
    ln, = ax.plot(xs, ys, color=color, lw=lw, solid_capstyle=cap,
                  solid_joinstyle="round", zorder=zorder)
    ln.set_sketch_params(scale, length, randomness)
    return ln


def _new_canvas():
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    return fig, ax


def _axes(ax, left=PLOT_L, bottom=PLOT_B, top=PLOT_T):
    _rough(ax, [left, left], [top, bottom], INK, 2.0, 1.0, 26, 2, zorder=2)
    _rough(ax, [left - 3, PLOT_R], [bottom, bottom], INK, 2.0, 1.0, 26, 2, zorder=2)


def _ticks_y(ax, positions, labels, axis_x=PLOT_L):
    for y, lab in zip(positions, labels):
        _rough(ax, [axis_x - 6, axis_x], [y, y], INK, 1.7, 0.9, 18, 2, zorder=2)
        ax.text(axis_x - 12, y, lab, ha="right", va="center", fontsize=12, color=INK, zorder=3)


def _title(ax, fig, title, avatar):
    ax.text(PLOT_L + (PLOT_R - PLOT_L) / 2, TITLE_Y, title, ha="center", va="center",
            fontsize=19, fontweight="bold", color=INK, zorder=5)
    if not avatar or not Path(avatar).exists():
        return
    try:
        fig.canvas.draw()
        bb = ax.texts[-1].get_window_extent(renderer=fig.canvas.get_renderer())
        cx = bb.x0 - 19
        img = plt.imread(str(avatar))
        r = 13.5
        im = ax.imshow(img, extent=(cx - r, cx + r, TITLE_Y + r, TITLE_Y - r),
                       zorder=6, interpolation="lanczos")
        im.set_clip_path(Circle((cx, TITLE_Y), r, transform=ax.transData))
    except Exception as exc:  # pragma: no cover
        print("avatar skipped:", exc)


def _legend(ax, fig, text, y=None, x=None):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    pad_x = 12
    probe = ax.text(0, 0, text, fontsize=12, color=INK, ha="left", va="center", zorder=7)
    bb = probe.get_window_extent(renderer=renderer)
    box_w = bb.width + pad_x * 2 + 22
    box_h = 32
    bx = (PLOT_L + 5) if x is None else x
    by = (PLOT_T + 8) if y is None else y
    box = FancyBboxPatch((bx, by), box_w, box_h, boxstyle="round,pad=0,rounding_size=6",
                         linewidth=1.25, edgecolor=INK, facecolor="white", zorder=6)
    box.set_sketch_params(1.3, 24, 2)
    ax.add_patch(box)
    sq = 9
    ax.add_patch(Rectangle((bx + pad_x, by + box_h / 2 - sq / 2), sq, sq,
                           facecolor=ORANGE, edgecolor="none", zorder=7))
    probe.set_position((bx + pad_x + sq + 9, by + box_h / 2 + 0.5))


def _footer(ax, fig, xlabel, watermark):
    ax.text(PLOT_L + (PLOT_R - PLOT_L) / 2, XLABEL_Y, xlabel, ha="center", va="center",
            fontsize=12.5, color=INK, zorder=3)
    wm = ax.text(PLOT_R, XLABEL_Y, watermark, ha="right", va="center", fontsize=10.5,
                 color=GREEN, zorder=3)
    fig.canvas.draw()
    wbb = wm.get_window_extent(renderer=fig.canvas.get_renderer())
    sx = wbb.x0 - 12
    for k in range(6):
        ang = math.pi / 2 + k * math.pi / 3
        _rough(ax, [sx, sx + 5.0 * math.cos(ang)], [XLABEL_Y, XLABEL_Y - 5.0 * math.sin(ang)],
               GREEN, 1.4, 0.5, 6, 2, zorder=3)


def _save(fig, out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_path), facecolor="white", metadata={"Date": None})
    plt.close(fig)
    text = out_path.read_text(encoding="utf-8")
    text = re.sub(r'width="[\d.]+pt" height="[\d.]+pt"', f'width="{W}" height="{H}"',
                  text, count=1)
    out_path.write_text(text, encoding="utf-8")


def render_line(points, title, ylabel, legend, out_path, avatar=None,
                watermark="hhxpoint.github.io"):
    points = [(p[0], float(p[1])) for p in points]
    first_day = points[0][0]
    points = [(first_day - timedelta(days=1), 0.0)] + points
    fig, ax = _new_canvas()
    _axes(ax)
    d0, d1 = points[0][0], points[-1][0]
    if d1 <= d0:
        d1 = d0 + timedelta(days=1)
    vmax = max(v for _, v in points)
    step = _nice_step(vmax / 3.2)
    tick_top = math.ceil(vmax / step) * step
    vtop = tick_top * 1.12

    def px(d):
        return PLOT_L + (d - d0).total_seconds() / (d1 - d0).total_seconds() * (PLOT_R - PLOT_L)

    def py(v):
        return PLOT_B - v / vtop * (PLOT_B - PLOT_T)

    vals = [_fmt(v) for v in np.arange(step, tick_top + 1e-9, step)]
    _ticks_y(ax, [py(v) for v in np.arange(step, tick_top + 1e-9, step)], vals)

    span_days = (d1 - d0).total_seconds() / 86400
    dfmt = "%b %d" if span_days <= 150 else ("%b %Y" if span_days <= 800 else "%Y")
    dates = [d0 + (d1 - d0) * f for f in (0.22, 0.5, 0.78)]
    for d in dates:
        xx = px(d)
        _rough(ax, [xx, xx], [PLOT_B, PLOT_B + 7], INK, 1.7, 0.9, 18, 2, zorder=2)
        ax.text(xx, PLOT_B + 22, d.strftime(dfmt), ha="center", va="center",
                fontsize=12, color=INK, zorder=3)

    xs = np.array([px(d) for d, _ in points])
    ys = np.array([py(v) for _, v in points])
    dx, dy = [], []
    for i in range(len(points) - 1):
        n = max(2, int(math.hypot(xs[i + 1] - xs[i], ys[i + 1] - ys[i]) / 2.5))
        for t in np.linspace(0, 1, n, endpoint=False):
            dx.append(xs[i] + (xs[i + 1] - xs[i]) * t)
            dy.append(ys[i] + (ys[i + 1] - ys[i]) * t)
    dx.append(xs[-1])
    dy.append(ys[-1])
    _rough(ax, dx, dy, ORANGE, 2.9, 1.1, 17, 2, zorder=4)

    ax.text(30, (PLOT_T + PLOT_B) / 2, ylabel, ha="center", va="center", rotation=90,
            fontsize=12.5, color=INK, zorder=3)
    _title(ax, fig, title, avatar)
    _legend(ax, fig, legend)
    _footer(ax, fig, "Date", watermark)
    _save(fig, out_path)


def render_bars(items, title, title_alt, legend, out_path, avatar=None,
                watermark="hhxpoint.github.io"):
    labels = [k for k, _ in items]
    values = [v for _, v in items]
    fig, ax = _new_canvas()
    bl, bt, bb = 168, 150, 559
    _rough(ax, [bl, bl], [bt, bb], INK, 2.0, 1.0, 26, 2, zorder=2)
    _rough(ax, [bl - 3, PLOT_R], [bb, bb], INK, 2.0, 1.0, 26, 2, zorder=2)

    n = len(values)
    vmax = max(values) if values else 1
    step = _nice_step(vmax / 3.2)
    tick_top = math.ceil(vmax / step) * step
    vtop = tick_top * 1.04
    slot = (bb - bt) / max(n, 1)
    bar_h = min(slot * 0.52, 44)

    def px(v):
        return bl + v / vtop * (PLOT_R - bl)

    def py(i):
        return bt + slot * (i + 0.5)

    _ticks_y(ax, [py(i) for i in range(n)], labels, axis_x=bl)
    for k in range(1, int(tick_top / step) + 1):
        x = step * k
        xx = px(x)
        _rough(ax, [xx, xx], [bb, bb + 7], INK, 1.7, 0.9, 18, 2, zorder=2)
        ax.text(xx, bb + 22, _fmt(x), ha="center", va="center", fontsize=12,
                color=INK, zorder=3)

    for i, v in enumerate(values):
        x0, x1 = bl, px(v)
        y0 = py(i) - bar_h / 2
        rect = Rectangle((x0, y0), max(x1 - x0, 1.5), bar_h, facecolor=ORANGE,
                         edgecolor="none", zorder=4)
        rect.set_sketch_params(0.55, 30, 2)
        ax.add_patch(rect)
        ax.text(x1 + 8, py(i), _fmt(v), ha="left", va="center", fontsize=11,
                color="#57606a", zorder=5)

    _title(ax, fig, title, avatar)
    _legend(ax, fig, legend, y=98)
    ax.text(bl + (PLOT_R - bl) / 2, XLABEL_Y, "Files by type", ha="center", va="center",
            fontsize=12.5, color=INK, zorder=3)
    wm = ax.text(PLOT_R, XLABEL_Y, watermark, ha="right", va="center", fontsize=10.5,
                 color=GREEN, zorder=3)
    fig.canvas.draw()
    wbb = wm.get_window_extent(renderer=fig.canvas.get_renderer())
    sx = wbb.x0 - 12
    for k in range(6):
        ang = math.pi / 2 + k * math.pi / 3
        _rough(ax, [sx, sx + 5.0 * math.cos(ang)], [XLABEL_Y, XLABEL_Y - 5.0 * math.sin(ang)],
               GREEN, 1.4, 0.5, 6, 2, zorder=3)
    _save(fig, out_path)


# --------------------------------------------------------------------------- data
def collect_line():
    out = git("log", "--format=%H%x09%at%x09%ae%x09%s")
    commits = []
    for line in out.splitlines():
        parts = line.split("\t", 3)
        if len(parts) < 4:
            continue
        sha, ts, email, subject = parts
        if email == BOT_EMAIL or subject.startswith(CHART_SUBJECTS):
            continue
        commits.append((int(ts), sha))
    commits.sort()
    per_day = Counter()
    for ts, _ in commits:
        per_day[datetime.fromtimestamp(ts, timezone.utc).date()] += 1
    days = sorted(per_day)
    pts, total = [], 0
    for d in days:
        total += per_day[d]
        pts.append((datetime(d.year, d.month, d.day), total))
    return pts, {"kind": "line", "points": [[p[0].date().isoformat(), p[1]] for p in pts]}


def collect_bars():
    names = [p for p in git("ls-tree", "-r", "--name-only", "HEAD").splitlines()
             if p and p not in CHART_FILES]
    counts = Counter(TYPE_MAP.get(Path(p).suffix.lower(), "Other") for p in names)
    items = counts.most_common()
    if len(items) > 5:
        head = items[:5]
        other = sum(n for _, n in items[5:])
        merged = False
        for i, (label, n) in enumerate(head):
            if label == "Other":
                head[i] = ("Other", n + other)
                merged = True
        if not merged:
            head.append(("Other", other))
        items = sorted(head, key=lambda x: -x[1])
    return items, len(names), {"kind": "bars", "items": [[k, v] for k, v in items],
                               "files": len(names)}


def fingerprint(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def update_readme(kind, files, today):
    path = Path("README.md")
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8")
    if "<!-- project-chart:start -->" not in text:
        return False
    if kind == "line":
        caption = f"Cumulative commits · generated from git history on {today}"
    else:
        caption = f"{files} files by type · snapshot {today}"
    new = re.sub(r"(<!-- project-chart:start -->.*?<sub>)(.*?)(</sub>)",
                 lambda m: m.group(1) + caption + m.group(3), text, count=1, flags=re.S)
    if new != text:
        path.write_text(new, encoding="utf-8", newline="")
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["line", "bars"], required=True)
    ap.add_argument("--repo", default=Path.cwd().name,
                    help="owner/name; defaults to the checkout directory name")
    ap.add_argument("--avatar", default=str(Path(__file__).with_name("avatar.png")))
    args = ap.parse_args()
    today = date.today().isoformat()
    files = 0
    slug = args.repo if "/" in args.repo else f"hhxpoint/{args.repo}"

    if args.kind == "line":
        pts, data = collect_line()
        svg = Path("assets/commit-history.svg")
    else:
        items, files, data = collect_bars()
        svg = Path("assets/project-composition.svg")

    fp = fingerprint(data)
    meta_path = Path("assets/chart-meta.json")
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    if svg.exists() and meta.get("kind") == args.kind and meta.get("fingerprint") == fp:
        print("chart is up to date")
        return

    if args.kind == "line":
        render_line(pts, "Commit History", "Cumulative commits",
                    slug, str(svg), avatar=args.avatar)
    else:
        render_bars(items, "Project Composition", "Project Composition",
                    slug, str(svg), avatar=args.avatar)
    update_readme(args.kind, files, today)
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps({"kind": args.kind, "fingerprint": fp, "updated": today},
                                    indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("chart refreshed")
    print("data:", json.dumps(data, ensure_ascii=False)[:300])


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.stderr.write(exc.stderr or str(exc))
        raise
