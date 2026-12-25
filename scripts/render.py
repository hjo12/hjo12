"""Generate theme-specific graphics and update just the controlled README block."""
import argparse
from html import escape
import json
from pathlib import Path
import re
from xml.etree import ElementTree

START = "<!-- portfolio:begin -->"
END = "<!-- portfolio:end -->"
# Accept cloc names without allowing markup or table delimiters into the README.
LANGUAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 +.#/()-]{0,63}")
FOOTER = ("Across public repositories maintained by [hjo12](https://github.com/hjo12), "
          "[GAIA Framework](https://github.com/gaia-framework) and "
          "[Kanban Tasker](https://github.com/kanban-tasker).")
PALETTE = ["#478ee8", "#a78bfa", "#35c8ae", "#ff885e", "#eac650", "#e879a8"]
FIXED = dict(zip(("TypeScript", "Kotlin", "C#", "Swift"), PALETTE))
# GitHub rewrites each prefers-color-scheme source when the viewer picks
# a fixed theme. A combined viewport/theme rule would lose its width guard.
VARIANTS = {"mobile": "(max-width: 560px)", "dark": "(prefers-color-scheme: dark)",
            "light": None}


def mobile_style():
    """Keep foreground/background paired even when device and site themes differ."""
    return ('<style>svg{background:#fff}'
            '@media (prefers-color-scheme:dark){svg{background:#0d1117}'
            'svg > text{fill:#f0f6fc}svg > text[fill="#59636e"]{fill:#a5afbc}'
            'svg > path[stroke="#d1d9e0"]{stroke:#30363d}}</style>')


def picture(name, alt):
    lines = ["<picture>"]
    for variant, media in VARIANTS.items():
        path = f"assets/{name}-{variant}.svg"
        if media:
            lines.append(f'  <source media="{media}" srcset="{path}">')
        else:
            lines.append(f'  <img width="880" src="{path}" alt="{escape(alt)}">')
    return "\n".join(lines + ["</picture>"])


def validate(report):
    if set(report) != {"repos", "counts"} or type(report["repos"]) is not int or not 0 < report["repos"] < 10000:
        raise ValueError("Invalid repository total")
    counts = report["counts"]
    if not isinstance(counts, dict) or not counts:
        raise ValueError("Missing source counts")
    if any(not isinstance(k, str) or k != k.strip() or not LANGUAGE.fullmatch(k) for k in counts):
        raise ValueError("Invalid language label")
    if any(type(v) is not int or not 0 < v < 1_000_000_000 for v in counts.values()):
        raise ValueError("Invalid line counts")


def compact(n):
    return f"{n/1e6:.1f}M" if n >= 1_000_000 else f"{n:,}"


def legend(rows):
    colors = FIXED.copy()
    free = [c for c in PALETTE if c not in {FIXED.get(n) for n, _ in rows[:4]}]
    items = []
    for label, n in rows[:4]:
        color = colors[label] if label in colors else free.pop(0)
        items.append((label, n, color))
    if len(rows) > 4:
        items.append((f"{len(rows)-4} more", sum(n for _, n in rows[4:]), "#8896aa"))
    return items


def chart(variant, metrics, items):
    mobile = variant == "mobile"
    dark = variant == "dark"
    w = 352 if mobile else 880
    fg, muted, rule = ("#f0f6fc", "#a5afbc", "#30363d") if dark else ("#1f2328", "#59636e", "#d1d9e0")
    out = [mobile_style()] if mobile else []
    for i, (value, label) in enumerate(metrics):
        x = w * (i + .5) / 3
        if i:
            out.append(f'<path d="M{w*i/3} 5v{42 if mobile else 46}" stroke="{rule}"/>')
        out.append(f'<text x="{x}" y="{23 if mobile else 25}" fill="{fg}" font-size="{20 if mobile else 26}" text-anchor="middle" font-weight="bold">{value}</text>')
        out.append(f'<text x="{x}" y="{43 if mobile else 47}" fill="{muted}" font-size="{11 if mobile else 14}" text-anchor="middle">{escape(label)}</text>')
    total = sum(n for _, n, _ in items)
    y = 65 if mobile else 66
    out.append(f'<clipPath id="bar"><rect y="{y}" width="{w}" height="9" rx="4.5"/></clipPath>')
    x = 0
    for _, n, color in items:
        width = (w - 2 * (len(items)-1)) * n / total
        out.append(f'<rect clip-path="url(#bar)" x="{x:.3f}" y="{y}" width="{width:.3f}" height="10" fill="{color}"/>')
        x += width + 2
    x = 0
    y += 30
    for name, n, color in items:
        label = f"{name}  {n/total:.1%}"
        span = 22 + sum(4 if c in " il.1" else 8 for c in label)
        if x + span > w:
            x = 0
            y += 24
        out.append(f'<circle cx="{x+5}" cy="{y-5}" r="5" fill="{color}"/>')
        out.append(f'<text x="{x+16}" y="{y}" fill="{fg}" font-size="{13 if mobile else 14}">{escape(label)}</text>')
        x += span + (8 if mobile else 20)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {y+14}" font-family="Arial,sans-serif">\n' + "\n".join(out) + "\n</svg>\n"


def render(report, readme):
    validate(report)
    if readme.count(START) != 1 or readme.count(END) != 1 or readme.index(START) >= readme.index(END):
        raise ValueError("Invalid README boundaries")
    before, rest = readme.split(START)
    previous, after = rest.split(END)
    rows = sorted(report["counts"].items(), key=lambda item: (-item[1], item[0]))
    total = sum(n for _, n in rows)
    old = re.search(r"\*\*Total\*\* \| \*\*([\d,]+)", previous)
    if old and total < .8 * int(old[1].replace(",", "")):
        raise ValueError("Source count fell by more than 20%. Review before publishing.")
    metrics = [(compact(total), "Source lines"), (len(rows), "Languages & formats"),
               (report["repos"], "Repos with code")]
    items = legend(rows)
    alt = " · ".join([f"{v} {k}" for v, k in metrics] + [f"{k} {v/total:.1%}" for k,v,_ in items])
    block = ["## Engineering overview", "", picture("overview", alt), "", "<details>",
             f"<summary>View all {len(rows)} languages and formats</summary>", "",
             "| Language or file type | Lines | Share |", "|---|---:|---:|"]
    for name, n in rows:
        percent = "&lt;0.01%" if n/total < .0001 else f"{n/total:.2%}"
        block.append(f"| {name} | {n:,} | {percent} |")
    block.extend([f"| **Total** | **{total:,}** | **100%** |", "", "</details>", "", FOOTER])
    result = {"README.md": before + START + "\n" + "\n".join(block) + "\n" + END + after}
    for variant in VARIANTS:
        svg = chart(variant, metrics, items)
        ElementTree.fromstring(svg)
        result[f"assets/overview-{variant}.svg"] = svg
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("summary", nargs="?", default=".cache/summary.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    files = render(json.loads(Path(args.summary).read_text()), Path("README.md").read_text())
    for path, content in files.items():
        if not Path(path).exists() or Path(path).read_text() != content:
            print("Changed", path)
            if not args.dry_run:
                Path(path).write_text(content)
