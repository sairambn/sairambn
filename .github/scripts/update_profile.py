#!/usr/bin/env python3
"""Generate dark/light editorial profile SVGs from live GitHub metrics."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = "sairambn"
NEETCODE_REPO = "sairambn/neetcode-250-daily"
NEETCODE_TOTAL = 250
BASICS_TOTAL = 30

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
      }
    }
    repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        name
        stargazerCount
        forkCount
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
  }
}
"""

THEMES = {
    "dark": {
        "bg": "#0b0d10",
        "surface": "#11151b",
        "surface_alt": "#151a22",
        "border": "#222936",
        "border_subtle": "#1a202b",
        "grid": "#161b24",
        "text": "#f4f6f8",
        "text_muted": "#9aa4b2",
        "text_dim": "#636e7e",
        "accent": "#d9f94e",
        "accent_soft": "#242c11",
        "accent_border": "#4a591c",
        "track": "#1c222d",
        "green": "#34d399",
    },
    "light": {
        "bg": "#fafafa",
        "surface": "#ffffff",
        "surface_alt": "#f3f4f6",
        "border": "#e2e5ea",
        "border_subtle": "#eceef2",
        "grid": "#eef0f4",
        "text": "#0f172a",
        "text_muted": "#475569",
        "text_dim": "#64748b",
        "accent": "#18181b",
        "accent_soft": "#f4f4f5",
        "accent_border": "#d4d4d8",
        "track": "#e5e7eb",
        "green": "#059669",
    },
}


def http_json(url: str, token: str | None = None, payload: dict | None = None) -> dict | list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-updater",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_metrics(token: str | None) -> dict:
    raw = http_json(
        "https://api.github.com/graphql",
        token=token,
        payload={"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}},
    )
    if "errors" in raw:
        raise RuntimeError(f"GraphQL error: {raw['errors']}")
    return raw


def fetch_neetcode_solved(token: str | None, fallback: int = 56) -> int:
    try:
        items = http_json(
            f"https://api.github.com/repos/{NEETCODE_REPO}/contents/solutions",
            token=token,
        )
        if isinstance(items, list):
            return sum(1 for item in items if item.get("type") == "dir")
    except (urllib.error.URLError, TimeoutError, ValueError):
        pass
    return fallback


def parse_stats(raw: dict, neetcode_solved: int) -> dict:
    user = raw["data"]["user"]
    contrib = user["contributionsCollection"]
    repos = user["repositories"]["nodes"]

    lang_totals: dict[str, dict] = {}
    stars = 0
    forks = 0
    for repo in repos:
        stars += int(repo.get("stargazerCount") or 0)
        forks += int(repo.get("forkCount") or 0)
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            color = edge["node"].get("color") or "#8b949e"
            size = int(edge["size"] or 0)
            entry = lang_totals.setdefault(name, {"size": 0, "color": color})
            entry["size"] += size

    total_bytes = sum(v["size"] for v in lang_totals.values()) or 1
    top_langs = sorted(
        (
            {
                "name": name,
                "size": info["size"],
                "color": info["color"],
                "pct": info["size"] / total_bytes * 100.0,
            }
            for name, info in lang_totals.items()
        ),
        key=lambda x: x["size"],
        reverse=True,
    )[:5]

    other_pct = max(0.0, 100.0 - sum(l["pct"] for l in top_langs))
    if other_pct >= 0.4 and len(top_langs) == 5:
        top_langs.append({"name": "Other", "size": 0, "color": "#6e7681", "pct": other_pct})

    return {
        "total_contributions": int(contrib["contributionCalendar"]["totalContributions"]),
        "commits": int(contrib["totalCommitContributions"]),
        "prs": int(contrib["totalPullRequestContributions"]),
        "issues": int(contrib["totalIssueContributions"]),
        "public_repos": int(user["repositories"]["totalCount"]),
        "followers": int(user["followers"]["totalCount"]),
        "stars": stars,
        "forks": forks,
        "neetcode_solved": int(neetcode_solved),
        "neetcode_total": NEETCODE_TOTAL,
        "languages": top_langs,
        "updated_date": datetime.now(timezone.utc).strftime("%b %d, %Y"),
    }


def fmt_num(n: int) -> str:
    return f"{n:,}"


def render_hero_svg(stats: dict, mode: str) -> str:
    t = THEMES[mode]
    updated = html.escape(stats["updated_date"])
    contrib = fmt_num(stats["total_contributions"])
    repos = str(stats["public_repos"])
    nc = f"{stats['neetcode_solved']}/{stats['neetcode_total']}"
    stars = str(stats["stars"])

    grid_lines = []
    for x in range(40, 880, 40):
        grid_lines.append(f'<line x1="{x}" y1="0" x2="{x}" y2="220" stroke="{t["grid"]}" stroke-width="1"/>')
    for y in range(40, 220, 40):
        grid_lines.append(f'<line x1="0" y1="{y}" x2="880" y2="{y}" stroke="{t["grid"]}" stroke-width="1"/>')
    grid_markup = "\n    ".join(grid_lines)

    status_bg = t["accent_soft"]
    status_border = t["accent_border"]
    status_dot = t["green"]
    bar_accent = t["accent"]

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="880" height="220" viewBox="0 0 880 220" role="img" aria-label="Sairam BN — Software Engineer, Full Stack and DSA">
  <defs>
    <style>
      .sans {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
      .mono {{ font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; }}
      @keyframes pulse {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .dot {{ animation: pulse 2.4s ease-in-out infinite; }}
    </style>
    <linearGradient id="fade-{mode}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{t['bg']}" stop-opacity="0.96"/>
      <stop offset="55%" stop-color="{t['bg']}" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="{t['bg']}" stop-opacity="0.88"/>
    </linearGradient>
    <clipPath id="card-clip-{mode}">
      <rect x="0.5" y="0.5" width="879" height="219" rx="14"/>
    </clipPath>
  </defs>

  <g clip-path="url(#card-clip-{mode})">
    <rect width="880" height="220" fill="{t['bg']}"/>
    {grid_markup}
    <rect width="880" height="220" fill="url(#fade-{mode})"/>

    <!-- Top accent rail -->
    <rect x="0" y="0" width="880" height="3" fill="{bar_accent}" opacity="0.9"/>

    <!-- Status pill -->
    <rect x="34" y="28" width="248" height="24" rx="12" fill="{status_bg}" stroke="{status_border}" stroke-width="1"/>
    <circle cx="49" cy="40" r="3.5" fill="{status_dot}" class="dot"/>
    <text x="61" y="44" class="mono" font-size="10.5" font-weight="600" fill="{t['text']}" letter-spacing="0.4">OPEN TO SDE · BLR / HYD / REMOTE</text>

    <!-- Coordinates -->
    <text x="846" y="44" class="mono" font-size="10" fill="{t['text_dim']}" text-anchor="end" letter-spacing="0.6">13.0109° N, 80.2354° E · CHENNAI</text>

    <!-- Name -->
    <text x="34" y="109" class="sans" font-size="48" font-weight="800" fill="{t['text']}" letter-spacing="-1.6">Sairam BN</text>

    <!-- Role line -->
    <text x="34" y="139" class="sans" font-size="16" font-weight="500" fill="{t['text_muted']}">Software Engineer · Full Stack · DSA · Asst. Prof (AI &amp; ML)</text>

    <!-- Credential line -->
    <text x="34" y="164" class="mono" font-size="11.5" fill="{t['text_dim']}">M.E. Computer Software Engineering · CEG, Anna University '25</text>

    <!-- Footer subtle update -->
    <text x="34" y="196" class="mono" font-size="10" fill="{t['text_dim']}" letter-spacing="0.5">SYNCED {updated.upper()} · GITHUB.COM/SAIRAMBN</text>

    <!-- Right-side 2x2 live metric tiles -->
    <g transform="translate(556, 72)">
      <rect x="0" y="0" width="138" height="58" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <text x="14" y="21" class="mono" font-size="9.5" fill="{t['text_dim']}" letter-spacing="0.8">CONTRIBUTIONS</text>
      <text x="14" y="46" class="sans" font-size="22" font-weight="700" fill="{t['text']}" letter-spacing="-0.5">{contrib}</text>

      <rect x="152" y="0" width="138" height="58" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <text x="166" y="21" class="mono" font-size="9.5" fill="{t['text_dim']}" letter-spacing="0.8">NEETCODE 250</text>
      <text x="166" y="46" class="sans" font-size="22" font-weight="700" fill="{t['text']}" letter-spacing="-0.5">{nc}</text>

      <rect x="0" y="70" width="138" height="58" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <text x="14" y="91" class="mono" font-size="9.5" fill="{t['text_dim']}" letter-spacing="0.8">PUBLIC REPOS</text>
      <text x="14" y="116" class="sans" font-size="22" font-weight="700" fill="{t['text']}" letter-spacing="-0.5">{repos}</text>

      <rect x="152" y="70" width="138" height="58" rx="10" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
      <text x="166" y="91" class="mono" font-size="9.5" fill="{t['text_dim']}" letter-spacing="0.8">STARS EARNED</text>
      <text x="166" y="116" class="sans" font-size="22" font-weight="700" fill="{t['text']}" letter-spacing="-0.5">{stars}</text>
    </g>
  </g>

  <rect x="0.5" y="0.5" width="879" height="219" rx="14" fill="none" stroke="{t['border']}" stroke-width="1"/>
</svg>
'''


def render_stats_svg(stats: dict, mode: str) -> str:
    t = THEMES[mode]
    solved = stats["neetcode_solved"]
    total = stats["neetcode_total"]
    pct = min(100.0, solved / total * 100.0) if total else 0.0
    bar_w = round(232 * pct / 100.0, 1)

    langs = stats["languages"]
    # Stacked bar segments inside width 232
    stack_rects = []
    cur_x = 0.0
    total_pct = sum(l["pct"] for l in langs) or 100.0
    for idx, lang in enumerate(langs):
        seg_w = (lang["pct"] / total_pct) * 232.0
        if idx == len(langs) - 1:
            seg_w = max(0.0, 232.0 - cur_x)
        if seg_w > 0.5:
            color = lang["color"] if lang["name"] != "CSS" or mode == "dark" else "#6366f1"
            stack_rects.append(
                f'<rect x="{cur_x:.1f}" y="0" width="{seg_w:.1f}" height="10" fill="{html.escape(color)}"/>'
            )
            cur_x += seg_w
    stack_markup = "\n        ".join(stack_rects)

    lang_rows = []
    for i, lang in enumerate(langs[:5]):
        ry = 112 + i * 17
        lname = html.escape(lang["name"])
        lpct = f"{lang['pct']:.1f}%"
        color = html.escape(lang["color"])
        lang_rows.append(
            f'<circle cx="621" cy="{ry - 3.5}" r="4" fill="{color}"/>'
            f'<text x="632" y="{ry}" class="sans" font-size="11.5" fill="{t["text"]}">{lname}</text>'
            f'<text x="848" y="{ry}" class="mono" font-size="11" fill="{t["text_muted"]}" text-anchor="end">{lpct}</text>'
        )
    lang_rows_markup = "\n  ".join(lang_rows)

    activity_rows = [
        ("Commits (1Y)", fmt_num(stats["commits"])),
        ("Total Contribs", fmt_num(stats["total_contributions"])),
        ("Pull Requests", fmt_num(stats["prs"])),
        ("Issues", fmt_num(stats["issues"])),
        ("Forks", fmt_num(stats["forks"])),
    ]
    act_markup_parts = []
    for i, (label, val) in enumerate(activity_rows):
        ry = 86 + i * 22
        act_markup_parts.append(
            f'<text x="34" y="{ry}" class="sans" font-size="12" fill="{t["text_muted"]}">{html.escape(label)}</text>'
            f'<text x="260" y="{ry}" class="mono" font-size="12.5" font-weight="600" fill="{t["text"]}" text-anchor="end">{html.escape(val)}</text>'
        )
    act_markup = "\n  ".join(act_markup_parts)

    accent_fill = t["accent"]
    bar_text_fill = t["text"]

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="880" height="205" viewBox="0 0 880 205" role="img" aria-label="GitHub Activity, NeetCode 250 Progress, and Language Distribution">
  <defs>
    <style>
      .sans {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
      .mono {{ font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; }}
      @keyframes grow {{
        from {{ width: 0; }}
        to {{ width: {bar_w}px; }}
      }}
      .nc-bar {{ animation: grow 1.1s ease-out forwards; }}
    </style>
    <clipPath id="lang-clip-{mode}">
      <rect x="0" y="0" width="232" height="10" rx="5"/>
    </clipPath>
  </defs>

  <rect x="0.5" y="0.5" width="879" height="204" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>

  <!-- Column dividers -->
  <line x1="293" y1="22" x2="293" y2="183" stroke="{t['border_subtle']}" stroke-width="1"/>
  <line x1="587" y1="22" x2="587" y2="183" stroke="{t['border_subtle']}" stroke-width="1"/>

  <!-- Panel 1: Activity -->
  <text x="34" y="38" class="mono" font-size="10" font-weight="700" fill="{t['text_dim']}" letter-spacing="1.2">01 · GITHUB ACTIVITY</text>
  <line x1="34" y1="50" x2="260" y2="50" stroke="{t['border_subtle']}" stroke-width="1"/>
  {act_markup}

  <!-- Panel 2: NeetCode 250 -->
  <text x="324" y="38" class="mono" font-size="10" font-weight="700" fill="{t['text_dim']}" letter-spacing="1.2">02 · NEETCODE 250 DAILY</text>
  <line x1="324" y1="50" x2="556" y2="50" stroke="{t['border_subtle']}" stroke-width="1"/>

  <text x="324" y="96" class="sans" font-size="34" font-weight="800" fill="{bar_text_fill}" letter-spacing="-1">{solved}<tspan class="mono" font-size="15" font-weight="500" fill="{t['text_dim']}" letter-spacing="0" dx="8">/ {total}</tspan></text>
  <text x="556" y="94" class="mono" font-size="13" font-weight="700" fill="{t['text_muted']}" text-anchor="end">{pct:.1f}%</text>

  <!-- Progress bar -->
  <rect x="324" y="112" width="232" height="10" rx="5" fill="{t['track']}"/>
  <rect x="324" y="112" width="{bar_w}" height="10" rx="5" fill="{accent_fill}" class="nc-bar"/>

  <!-- Language pills & basics -->
  <g transform="translate(324, 138)">
    <rect x="0" y="0" width="76" height="22" rx="6" fill="{t['surface_alt']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="38" y="14.5" class="mono" font-size="10" fill="{t['text_muted']}" text-anchor="middle">Python</text>

    <rect x="84" y="0" width="60" height="22" rx="6" fill="{t['surface_alt']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="114" y="14.5" class="mono" font-size="10" fill="{t['text_muted']}" text-anchor="middle">Java</text>

    <rect x="152" y="0" width="54" height="22" rx="6" fill="{t['surface_alt']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="179" y="14.5" class="mono" font-size="10" fill="{t['text_muted']}" text-anchor="middle">C++</text>
  </g>
  <text x="324" y="182" class="mono" font-size="10" fill="{t['text_dim']}">BASICS {BASICS_TOTAL}/{BASICS_TOTAL} COMPLETE · AUTO-SYNCED</text>

  <!-- Panel 3: Languages -->
  <text x="616" y="38" class="mono" font-size="10" font-weight="700" fill="{t['text_dim']}" letter-spacing="1.2">03 · CODEBASE MIX</text>
  <line x1="616" y1="50" x2="848" y2="50" stroke="{t['border_subtle']}" stroke-width="1"/>

  <g transform="translate(616, 72)">
    <rect x="0" y="0" width="232" height="10" rx="5" fill="{t['track']}"/>
    <g clip-path="url(#lang-clip-{mode})">
        {stack_markup}
    </g>
  </g>

  {lang_rows_markup}
</svg>
'''


def update_readme_markers(readme_path: Path, stats: dict) -> None:
    if not readme_path.exists():
        return
    text = readme_path.read_text(encoding="utf-8")
    nc_text = f"{stats['neetcode_solved']} / {stats['neetcode_total']}"
    updated = re.sub(
        r"(<!--NEETCODE_PROGRESS-->).*?(<!--/NEETCODE_PROGRESS-->)",
        rf"\1{nc_text}\2",
        text,
        flags=re.DOTALL,
    )
    if updated != text:
        readme_path.write_text(updated, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", help="Optional local GraphQL JSON snapshot file")
    parser.add_argument("--neetcode", type=int, default=None, help="Override NeetCode solved count")
    parser.add_argument("--out-dir", default="assets", help="Output directory for SVG files")
    args = parser.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")

    if args.snapshot:
        raw = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
        solved = args.neetcode if args.neetcode is not None else 56
    else:
        raw = fetch_metrics(token)
        solved = args.neetcode if args.neetcode is not None else fetch_neetcode_solved(token)

    stats = parse_stats(raw, solved)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for mode in ("dark", "light"):
        (out_dir / f"hero-{mode}.svg").write_text(render_hero_svg(stats, mode), encoding="utf-8")
        (out_dir / f"stats-{mode}.svg").write_text(render_stats_svg(stats, mode), encoding="utf-8")

    update_readme_markers(Path("README.md"), stats)
    print(f"Updated SVGs for {USERNAME}: {stats['total_contributions']} contribs, {solved}/{NEETCODE_TOTAL} NeetCode")


if __name__ == "__main__":
    main()
