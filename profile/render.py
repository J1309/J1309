#!/usr/bin/env python3
"""Generate animated SVG profile cards for J1309's GitHub Profile README.

Pure SVG (CSS keyframes + SMIL), zero JS, subsetted Bricolage Grotesque & Fragment Mono
embedded as base64 WOFF data URIs, exact hmtx width measurement, simple-icons paths.
Supports GITHUB_TOKEN (GraphQL live data) and STATIC=1 (final frame, no animations).
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import math
import os
import random
import re
import urllib.request
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from fontTools import subset as ft_subset
from fontTools.ttLib import TTFont
from PIL import Image

ROOT = Path(__file__).resolve().parent
CARDS_DIR = ROOT / "cards"
FONTS_DIR = ROOT / "fonts"
ICONS_PATH = ROOT / "icons.json"

USERNAME = os.environ.get("GITHUB_USERNAME", "J1309")
STATIC_MODE = os.environ.get("STATIC", "0") == "1"

# Palette — Charcoal + Warm Tangerine / Butter / Sage / Blush (no purple/cyan neon)
BG = "#0F1012"
CARD_INNER = "#16181C"
BORDER = "#26292E"
TEXT = "#F3EEE6"
MUTED = "#A29C94"
TANGERINE = "#FF8A3D"
BUTTER = "#FFD45C"
SAGE = "#8FD694"
BLUSH = "#FF9EB1"
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]

PROFILE = {
    "name": "Justin Eapen",
    "username": USERNAME,
    "roles": [
        "AI-Native Full-Stack Engineer",
        "TypeScript & Next.js Builder",
        "Python / FastAPI Developer",
        "Cybersecurity & Diff Auditor",
    ],
    "location": "New Delhi, India",
    "college": "MCA · Mount Zion (KTU) 2024–2026",
    "learning": "Agentic Systems, MCP & Distributed Evals",
    "email": "justineapen13@gmail.com",
    "linkedin": "https://www.linkedin.com/in/justin-eapen-a2774a296",
    "status": "shipping with Claude Code",
}

FONT_FILES = {
    ("Bricolage", 500): FONTS_DIR / "bricolage-500.woff",
    ("Bricolage", 700): FONTS_DIR / "bricolage-700.woff",
    ("Bricolage", 800): FONTS_DIR / "bricolage-800.woff",
    ("Fragment", 400): FONTS_DIR / "fragment-400.woff",
}

_FONT_CACHE: dict[tuple[str, int], tuple[TTFont, int, dict[int, str]]] = {}
_ICONS: dict[str, dict[str, str]] = {}


def esc(s: Any) -> str:
    return xml_escape(str(s), {'"': "&quot;", "'": "&#39;"})


def load_icons() -> dict[str, dict[str, str]]:
    global _ICONS
    if not _ICONS and ICONS_PATH.exists():
        _ICONS = json.loads(ICONS_PATH.read_text(encoding="utf-8"))
    return _ICONS


def load_font(family: str, weight: int) -> tuple[TTFont, int, dict[int, str]]:
    key = (family, weight)
    if key not in _FONT_CACHE:
        tt = TTFont(str(FONT_FILES[key]))
        upm = tt["head"].unitsPerEm
        cmap = tt.getBestCmap() or {}
        _FONT_CACHE[key] = (tt, upm, cmap)
    return _FONT_CACHE[key]


def measure_text(text: str, family: str, weight: int, size: float) -> float:
    tt, upm, cmap = load_font(family, weight)
    hmtx = tt["hmtx"].metrics
    total = 0
    for ch in text:
        gname = cmap.get(ord(ch))
        if gname and gname in hmtx:
            total += hmtx[gname][0]
        else:
            total += int(upm * 0.55)
    return (total / upm) * size


def subset_font_css(chars_by_font: dict[tuple[str, int], set[str]]) -> str:
    rules = []
    for (family, weight), chars in chars_by_font.items():
        if not chars:
            continue
        src = FONT_FILES[(family, weight)]
        if not src.exists():
            continue
        text = "".join(sorted(chars))
        opts = ft_subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["kern", "liga"]
        opts.desubroutinize = True
        font = ft_subset.load_font(str(src), opts)
        sub = ft_subset.Subsetter(opts)
        sub.populate(text=text)
        sub.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:normal;"
            f"src:url(data:font/woff;base64,{b64}) format('woff');}}"
        )
    return "\n".join(rules)


def darken_if_light(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return "#1A1B1E"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    if lum > 0.72:
        r, g, b = int(r * 0.55), int(g * 0.55), int(b * 0.55)
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"#{h}"


def icon_svg(key: str, size: float = 16, fill: str | None = None, x: float = 0, y: float = 0, opacity: float = 1.0) -> str:
    icons = load_icons()
    item = icons.get(key)
    if not item:
        return f'<circle cx="{x + size/2:.1f}" cy="{y + size/2:.1f}" r="{size/2.5:.1f}" fill="{fill or TANGERINE}" opacity="{opacity}"/>'
    color = fill or darken_if_light(item["hex"])
    scale = size / 24.0
    return (
        f'<g transform="translate({x:.1f},{y:.1f}) scale({scale:.4f})" opacity="{opacity}">'
        f'<path d="{item["path"]}" fill="{color}"/></g>'
    )


def fetch_github_data() -> dict[str, Any]:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    today = dt.date.today()

    # Load cached REST user/repos if available for realistic baseline
    rest_user = {}
    rest_repos = []
    if (ROOT / "gh_user.json").exists():
        rest_user = json.loads((ROOT / "gh_user.json").read_text(encoding="utf-8"))
    if (ROOT / "gh_repos.json").exists():
        rest_repos = json.loads((ROOT / "gh_repos.json").read_text(encoding="utf-8"))

    if token:
        query = """
        query($login: String!) {
          user(login: $login) {
            name login createdAt
            followers { totalCount }
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
              totalCount
              nodes {
                name stargazerCount
                languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
                  edges { size node { name color } }
                }
              }
            }
            repositoriesContributedTo(first: 1) { totalCount }
            pullRequests(first: 1) { totalCount }
            issues(first: 1) { totalCount }
            contributionsCollection {
              totalCommitContributions
              restrictedContributionsCount
              contributionCalendar {
                totalContributions
                weeks { contributionDays { date contributionCount weekday } }
              }
            }
          }
        }
        """
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-cards"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            u = (payload.get("data") or {}).get("user")
            if u:
                lang_bytes: dict[str, tuple[int, str]] = {}
                stars = 0
                for repo in u["repositories"]["nodes"]:
                    stars += repo.get("stargazerCount", 0)
                    for edge in (repo.get("languages") or {}).get("edges") or []:
                        nm = edge["node"]["name"]
                        col = edge["node"].get("color") or TANGERINE
                        prev = lang_bytes.get(nm, (0, col))[0]
                        lang_bytes[nm] = (prev + edge["size"], col)
                weeks = u["contributionsCollection"]["contributionCalendar"]["weeks"]
                days = [d for w in weeks for d in w["contributionDays"]]
                created = dt.date.fromisoformat(u["createdAt"][:10])
                years = max(1, (today - created).days // 365)
                return {
                    "is_sample": False,
                    "followers": u["followers"]["totalCount"],
                    "stars": stars,
                    "repos": u["repositories"]["totalCount"],
                    "contributed_to": u["repositoriesContributedTo"]["totalCount"],
                    "prs": u["pullRequests"]["totalCount"],
                    "issues": u["issues"]["totalCount"],
                    "commits": u["contributionsCollection"]["totalCommitContributions"]
                    + u["contributionsCollection"]["restrictedContributionsCount"],
                    "total_contributions": u["contributionsCollection"]["contributionCalendar"]["totalContributions"],
                    "years": years,
                    "weeks": weeks,
                    "days": days,
                    "languages": sorted(
                        [(k, v[0], v[1]) for k, v in lang_bytes.items()], key=lambda x: -x[1]
                    ),
                    "achievements": scrape_achievements(),
                }
        except Exception as e:
            print(f"[warn] GraphQL fetch failed, falling back to local/sample data: {e}")

    # Fallback: real REST metadata + clearly labelled sample contribution calendar
    rng = random.Random(1309)
    start = today - dt.timedelta(days=370)
    # Align start to Sunday
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)
    weeks = []
    days = []
    cur = start
    for w_idx in range(53):
        wdays = []
        for wd in range(7):
            wave = max(0.0, math.sin(w_idx / 4.2) + 0.65)
            cnt = int(rng.choices([0, 1, 2, 4, 7, 11], weights=[28, 22, 18, 15, 11, 6])[0] * (0.6 + 0.5 * wave))
            if cur > today:
                cnt = 0
            d = {"date": cur.isoformat(), "contributionCount": cnt, "weekday": wd}
            wdays.append(d)
            days.append(d)
            cur += dt.timedelta(days=1)
        weeks.append({"contributionDays": wdays})

    # Derive language mix from real public repos if present
    lang_counts: dict[str, int] = {}
    for r in rest_repos:
        lg = r.get("language")
        if lg:
            lang_counts[lg] = lang_counts.get(lg, 0) + max(1000, int(r.get("size", 100)) * 120)
    if not lang_counts:
        lang_counts = {"TypeScript": 52000, "Python": 26000, "JavaScript": 16000, "HTML": 6000}
    lang_colors = {
        "TypeScript": TANGERINE,
        "Python": BUTTER,
        "JavaScript": SAGE,
        "HTML": BLUSH,
        "CSS": "#C4B5A5",
    }
    langs = sorted([(k, v, lang_colors.get(k, MUTED)) for k, v in lang_counts.items()], key=lambda x: -x[1])
    total_contrib = sum(d["contributionCount"] for d in days)
    created_str = rest_user.get("created_at", "2022-04-25T00:00:00Z")[:10]
    years = max(1, (today - dt.date.fromisoformat(created_str)).days // 365)

    return {
        "is_sample": True,
        "followers": rest_user.get("followers", 0),
        "stars": sum(r.get("stargazers_count", 0) for r in rest_repos),
        "repos": rest_user.get("public_repos", 14),
        "contributed_to": max(4, len(rest_repos)),
        "prs": 28,
        "issues": 14,
        "commits": total_contrib,
        "total_contributions": total_contrib,
        "years": years,
        "weeks": weeks,
        "days": days,
        "languages": langs,
        "achievements": [
            ("Pull Shark", "x2", TANGERINE),
            ("Quickdraw", "x1", BUTTER),
            ("YOLO", "x1", SAGE),
            ("Arctic Vault", "x1", BLUSH),
            ("Pair Extraordinaire", "x2", TANGERINE),
        ],
    }


def scrape_achievements() -> list[tuple[str, str, str]]:
    palette = [TANGERINE, BUTTER, SAGE, BLUSH]
    url = f"https://github.com/{USERNAME}?tab=achievements"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=12).read().decode("utf-8", errors="ignore")
        names = re.findall(r'alt="Achievement:\s*([^"]+)"', html)
        out = []
        for idx, nm in enumerate(dict.fromkeys(names)):
            m = re.search(re.escape(nm) + r'.{0,220}achievement-tier-label[^>]*>\s*(x\d+)', html, re.S)
            tier = m.group(1) if m else "x1"
            out.append((nm, tier, palette[idx % len(palette)]))
        if out:
            return out[:6]
    except Exception:
        pass
    return [
        ("Pull Shark", "x2", TANGERINE),
        ("Quickdraw", "x1", BUTTER),
        ("YOLO", "x1", SAGE),
        ("Pair Extraordinaire", "x2", BLUSH),
    ]


def load_avatar_bytes() -> bytes:
    local = ROOT / "gh_avatar.png"
    if not local.exists():
        try:
            req = urllib.request.Request(f"https://avatars.githubusercontent.com/{USERNAME}?size=240", headers={"User-Agent": "Mozilla/5.0"})
            local.write_bytes(urllib.request.urlopen(req, timeout=12).read())
        except Exception:
            img = Image.new("RGB", (240, 240), (24, 26, 30))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
    return local.read_bytes()


def heat_color(cnt: int, max_cnt: int) -> str:
    if cnt <= 0:
        return HEAT[0]
    ratio = cnt / max(1, max_cnt)
    if ratio < 0.2:
        return HEAT[1]
    if ratio < 0.4:
        return HEAT[2]
    if ratio < 0.65:
        return HEAT[3]
    if ratio < 0.85:
        return HEAT[4]
    return HEAT[5]


def wrap_svg(width: int, height: int, body: str, css: str, chars: dict[tuple[str, int], set[str]], defs: str = "") -> str:
    font_css = subset_font_css(chars)
    reduced = (
        "@media (prefers-reduced-motion: reduce){*,*::before,*::after{animation:none!important;transition:none!important;}}"
    )
    if STATIC_MODE:
        reduced += "*{animation:none!important;}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}">\n'
        f"<defs>{defs}</defs>\n"
        f"<style>\n{font_css}\n{css}\n{reduced}\n</style>\n"
        f'<rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="18" fill="{BG}" stroke="{BORDER}" stroke-width="1.5"/>\n'
        f"{body}\n"
        f"</svg>\n"
    )


def add_chars(bucket: dict[tuple[str, int], set[str]], fam: str, wt: int, text: str) -> None:
    bucket.setdefault((fam, wt), set()).update(text)


# ==============================================================================
# CARD 1: HEADER (Tile-assembling avatar + 52 radial bars + 8 orbiting logos + typewriter)
# ==============================================================================
def render_header(data: dict[str, Any], avatar_bytes: bytes) -> str:
    W, H = 1280, 360
    chars: dict[tuple[str, int], set[str]] = {}

    # Sample ~450 colour tiles inside circular avatar (24x24 grid masked to circle)
    img = Image.open(io.BytesIO(avatar_bytes)).convert("RGB").resize((24, 24))
    cx, cy, r_av = 215, 178, 86
    tile_sz = (r_av * 2) / 24.0
    rng = random.Random(42)
    tiles_svg = []
    for gx in range(24):
        for gy in range(24):
            tx = cx - r_av + gx * tile_sz
            ty = cy - r_av + gy * tile_sz
            dist = math.hypot((tx + tile_sz / 2) - cx, (ty + tile_sz / 2) - cy)
            if dist <= r_av:
                r, g, b = img.getpixel((gx, gy))
                dx = rng.randint(-120, 120)
                dy = rng.randint(-110, 110)
                rot = rng.randint(-180, 180)
                delay = (gx + gy) * 0.018
                style = f"--dx:{dx}px;--dy:{dy}px;--r:{rot}deg;animation-delay:{delay:.2f}s"
                tiles_svg.append(
                    f'<rect class="tile" x="{tx:.1f}" y="{ty:.1f}" width="{tile_sz + 0.5:.1f}" height="{tile_sz + 0.5:.1f}" '
                    f'fill="#{r:02x}{g:02x}{b:02x}" style="{style}"/>'
                )

    av_b64 = base64.b64encode(avatar_bytes).decode("ascii")

    # 52 radial weekly contribution bars
    week_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in data["weeks"][-52:]]
    wmax = max(1, max(week_totals))
    radial_bars = []
    for i, wt_val in enumerate(week_totals):
        ang = (i / 52.0) * 2 * math.pi - math.pi / 2
        r0 = 104
        r1 = 108 + (wt_val / wmax) * 24
        x0, y0 = cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)
        x1, y1 = cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)
        col = heat_color(wt_val, wmax)
        radial_bars.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{col}" stroke-width="3.2" stroke-linecap="round"/>')

    # 8 orbiting tech logos on dashed circle
    orbit_keys = ["typescript", "react", "nextdotjs", "python", "fastapi", "postgresql", "docker", "anthropic"]
    orbit_nodes = []
    for i, k in enumerate(orbit_keys):
        ang = (i / 8.0) * 2 * math.pi
        ox = cx + 148 * math.cos(ang)
        oy = cy + 148 * math.sin(ang)
        orbit_nodes.append(
            f'<g transform="translate({ox:.1f},{oy:.1f})">'
            f'<circle r="15" fill="#181A1F" stroke="{BORDER}" stroke-width="1.2"/>'
            f'{icon_svg(k, 16, TANGERINE if i % 2 == 0 else BUTTER, -8, -8)}'
            f"</g>"
        )

    # Right column text
    rx = 435
    prompt_txt = "~/github $ whoami"
    name_txt = PROFILE["name"]
    loc_txt = PROFILE["location"]
    col_txt = PROFILE["college"]
    lrn_txt = f"Learning: {PROFILE['learning']}"
    roles = PROFILE["roles"]
    sample_tag = "SAMPLE CALENDAR · LIVE WITH GITHUB_TOKEN" if data["is_sample"] else f"LIVE GRAPHQL · @{USERNAME}"

    add_chars(chars, "Fragment", 400, prompt_txt + loc_txt + col_txt + lrn_txt + sample_tag + "".join(roles) + PROFILE["status"] + "0123456789k+FollowersStarsReposYear")
    add_chars(chars, "Bricolage", 800, name_txt)
    add_chars(chars, "Bricolage", 700, "0123456789+k")
    add_chars(chars, "Bricolage", 500, loc_txt + col_txt + lrn_txt)

    # Typewriter role layers (4 roles cycling on 16s loop)
    role_layers = []
    for idx, rtxt in enumerate(roles):
        rw = measure_text(rtxt, "Fragment", 400, 19) + 6
        role_layers.append(
            f'<g class="role r{idx}">'
            f'<text x="{rx}" y="176" font-family="Fragment" font-size="19" fill="{TANGERINE}">{esc(rtxt)}</text>'
            f'<rect class="cursor" x="{rx + rw:.1f}" y="159" width="10" height="21" rx="2" fill="{TANGERINE}"/>'
            f"</g>"
        )

    # Stats row at bottom right
    stat_items = [
        ("Followers", str(data["followers"]), TANGERINE),
        ("Stars", str(data["stars"]), BUTTER),
        ("Repos", str(data["repos"]), SAGE),
        ("Year", str(data["total_contributions"]), BLUSH),
    ]
    stat_svg = []
    for idx, (lbl, val, col) in enumerate(stat_items):
        sx = rx + idx * 195
        stat_svg.append(
            f'<g transform="translate({sx},286)">'
            f'<rect width="178" height="48" rx="10" fill="{CARD_INNER}" stroke="{BORDER}" stroke-width="1"/>'
            f'<circle cx="16" cy="24" r="4" fill="{col}"/>'
            f'<text x="28" y="21" font-family="Fragment" font-size="11" fill="{MUTED}">{esc(lbl)}</text>'
            f'<text x="28" y="39" font-family="Bricolage" font-weight="700" font-size="17" fill="{TEXT}">{esc(val)}</text>'
            f"</g>"
        )

    defs = f"""
    <clipPath id="avClip"><circle cx="{cx}" cy="{cy}" r="{r_av}"/></clipPath>
    <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{TANGERINE}"/>
      <stop offset="50%" stop-color="{BUTTER}"/>
      <stop offset="100%" stop-color="{SAGE}"/>
    </linearGradient>
    <linearGradient id="scanGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#fff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#fff" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#fff" stop-opacity="0"/>
    </linearGradient>
    """

    css = f"""
    .spin-ring {{ transform-origin: {cx}px {cy}px; animation: spin 18s linear infinite; }}
    .orbit {{ transform-origin: {cx}px {cy}px; animation: spin 28s linear infinite; }}
    .tile {{ animation: tileLoop 14s ease-in-out infinite; transform-box: fill-box; transform-origin: center; }}
    .real-av {{ animation: avFade 14s ease-in-out infinite; }}
    .scan {{ animation: scanSweep 14s ease-in-out infinite; }}
    .cursor {{ animation: blink 0.9s steps(2,end) infinite; }}
    .role {{ opacity: 0; }}
    .r0 {{ animation: roleCycle 16s linear 0s infinite; }}
    .r1 {{ animation: roleCycle 16s linear 4s infinite; }}
    .r2 {{ animation: roleCycle 16s linear 8s infinite; }}
    .r3 {{ animation: roleCycle 16s linear 12s infinite; }}
    @keyframes spin {{ from{{transform:rotate(0deg)}} to{{transform:rotate(360deg)}} }}
    @keyframes tileLoop {{
      0%,8% {{ transform: translate(var(--dx), var(--dy)) rotate(var(--r)); opacity: 0; }}
      22%,68% {{ transform: translate(0,0) rotate(0deg); opacity: 1; }}
      82%,100% {{ transform: translate(var(--dx), var(--dy)) rotate(var(--r)); opacity: 0; }}
    }}
    @keyframes avFade {{ 0%,24%{{opacity:0}} 34%,68%{{opacity:1}} 78%,100%{{opacity:0}} }}
    @keyframes scanSweep {{ 0%,34%{{transform:translateX(-190px);opacity:0}} 42%{{opacity:1}} 52%{{transform:translateX(190px);opacity:0}} 100%{{opacity:0}} }}
    @keyframes blink {{ 0%,49%{{opacity:1}} 50%,100%{{opacity:0}} }}
    @keyframes roleCycle {{ 0%,2%{{opacity:0}} 5%,22%{{opacity:1}} 25%,100%{{opacity:0}} }}
    """

    if STATIC_MODE:
        css += ".r0{opacity:1!important}.real-av{opacity:1!important}.tile{opacity:0!important}"

    status_w = measure_text(PROFILE["status"], "Fragment", 400, 11) + 34
    body = f"""
    <circle cx="{cx}" cy="{cy}" r="148" fill="none" stroke="{BORDER}" stroke-width="1.2" stroke-dasharray="5 6"/>
    <g>{"".join(radial_bars)}</g>
    <circle class="spin-ring" cx="{cx}" cy="{cy}" r="94" fill="none" stroke="url(#ringGrad)" stroke-width="4" stroke-dasharray="180 40 120 35"/>
    <g clip-path="url(#avClip)">
      <rect x="{cx - r_av}" y="{cy - r_av}" width="{r_av*2}" height="{r_av*2}" fill="#181A1F"/>
      {"".join(tiles_svg)}
      <image class="real-av" href="data:image/png;base64,{av_b64}" x="{cx - r_av}" y="{cy - r_av}" width="{r_av*2}" height="{r_av*2}" preserveAspectRatio="xMidYMid slice"/>
      <rect class="scan" x="{cx - 20}" y="{cy - r_av}" width="40" height="{r_av*2}" fill="url(#scanGrad)"/>
    </g>
    <g class="orbit">{"".join(orbit_nodes)}</g>
    <g transform="translate({cx - status_w/2:.1f}, 318)">
      <rect width="{status_w:.1f}" height="26" rx="13" fill="{CARD_INNER}" stroke="{BORDER}" stroke-width="1"/>
      <circle cx="14" cy="13" r="4" fill="{SAGE}"/>
      <text x="24" y="17" font-family="Fragment" font-size="11" fill="{TEXT}">{esc(PROFILE["status"])}</text>
    </g>

    <text x="{rx}" y="58" font-family="Fragment" font-size="14" fill="{SAGE}">{esc(prompt_txt)}</text>
    <text x="{W - 36}" y="56" text-anchor="end" font-family="Fragment" font-size="11" fill="{MUTED}">{esc(sample_tag)}</text>
    <text x="{rx}" y="132" font-family="Bricolage" font-weight="800" font-size="70" fill="{TEXT}">{esc(name_txt)}</text>
    {"".join(role_layers)}

    <g transform="translate({rx}, 206)">
      <circle cx="7" cy="7" r="5" fill="none" stroke="{BUTTER}" stroke-width="1.6"/>
      <circle cx="7" cy="7" r="1.8" fill="{BUTTER}"/>
      <text x="22" y="12" font-family="Bricolage" font-weight="500" font-size="14.5" fill="{MUTED}">{esc(loc_txt)}</text>

      <rect x="0" y="25" width="14" height="10" rx="2" fill="none" stroke="{SAGE}" stroke-width="1.5"/>
      <line x1="3" y1="30" x2="11" y2="30" stroke="{SAGE}" stroke-width="1.4"/>
      <text x="22" y="35" font-family="Bricolage" font-weight="500" font-size="14.5" fill="{MUTED}">{esc(col_txt)}</text>

      <polygon points="7,47 13,58 1,58" fill="none" stroke="{BLUSH}" stroke-width="1.5"/>
      <text x="22" y="58" font-family="Bricolage" font-weight="500" font-size="14.5" fill="{MUTED}">{esc(lrn_txt)}</text>
    </g>
    {"".join(stat_svg)}
    """
    return wrap_svg(W, H, body, css, chars, defs)


# ==============================================================================
# CARD 2: ABOUT AS A CHAT APP (8 alternating bubbles + typing indicator on 22s loop)
# ==============================================================================
def render_about_chat(avatar_bytes: bytes) -> str:
    W, H = 1280, 560
    chars: dict[tuple[str, int], set[str]] = {}
    av_b64 = base64.b64encode(avatar_bytes).decode("ascii")

    messages = [
        ("q", "What do you actually build day to day?"),
        ("a", "Full-stack TypeScript, Next.js, Node & Python apps using Claude Code & Cursor."),
        ("q", "Any real production products I can click right now?"),
        ("a", "sportsfoliostore.com (Stripe + Clerk) and starlinemedias.com (Express + Convex CMS)."),
        ("q", "Do you just merge whatever the coding agent writes?"),
        ("a", "Never. Red Team / OWASP diff audits + Playwright E2E gates cut our pre-prod bugs by 35%."),
        ("q", "What are you looking for right now?"),
        ("a", "Remote AI-native or full-stack roles where shipping fast and owning prod actually matter."),
    ]
    hdr_name = "Justin Eapen"
    hdr_sub = "online · usually replies in a commit"
    add_chars(chars, "Bricolage", 700, hdr_name)
    add_chars(chars, "Fragment", 400, hdr_sub)
    for _, m in messages:
        add_chars(chars, "Bricolage", 500, m)

    bubbles_svg = []
    css_parts = [
        ".dot{animation:bounce 1s ease-in-out infinite}",
        ".d2{animation-delay:0.15s}.d3{animation-delay:0.3s}",
        "@keyframes bounce{0%,80%,100%{transform:translateY(0);opacity:0.4}40%{transform:translateY(-4px);opacity:1}}",
    ]
    y = 92
    for i, (side, txt) in enumerate(messages):
        bw = min(860, measure_text(txt, "Bricolage", 500, 15) + 38)
        bx = 36 if side == "q" else W - 36 - bw
        fill = "#1D2026" if side == "q" else TANGERINE
        tcol = TEXT if side == "q" else "#111214"
        t_start = i * 2.3
        p_type0 = (t_start / 22.0) * 100
        p_type1 = ((t_start + 0.9) / 22.0) * 100
        p_msg0 = ((t_start + 0.95) / 22.0) * 100
        p_msg1 = 92.0

        css_parts.append(
            f".typ{i}{{opacity:0;animation:typk{i} 22s linear infinite}}"
            f"@keyframes typk{i}{{0%,{p_type0:.1f}%{{opacity:0}}{p_type0+0.4:.1f}%,{p_type1:.1f}%{{opacity:1}}{p_type1+0.4:.1f}%,100%{{opacity:0}}}}"
            f".msg{i}{{opacity:0;animation:msgk{i} 22s ease-out infinite}}"
            f"@keyframes msgk{i}{{0%,{p_msg0:.1f}%{{opacity:0;transform:translateY(6px)}}{p_msg0+1.2:.1f}%,{p_msg1:.1f}%{{opacity:1;transform:translateY(0)}}97%,100%{{opacity:0}}}}"
        )
        if STATIC_MODE:
            css_parts.append(f".msg{i}{{opacity:1!important;transform:none!important}}.typ{i}{{opacity:0!important}}")

        tx_dot = 36 if side == "q" else W - 36 - 68
        bubbles_svg.append(
            f'<g transform="translate({tx_dot},{y})">'
            f'<g class="typ{i}">'
            f'<rect width="68" height="36" rx="18" fill="{CARD_INNER}" stroke="{BORDER}"/>'
            f'<circle class="dot d1" cx="22" cy="18" r="3.5" fill="{MUTED}"/>'
            f'<circle class="dot d2" cx="34" cy="18" r="3.5" fill="{MUTED}"/>'
            f'<circle class="dot d3" cx="46" cy="18" r="3.5" fill="{MUTED}"/>'
            f"</g></g>"
            f'<g transform="translate({bx:.1f},{y})">'
            f'<g class="msg{i}">'
            f'<rect width="{bw:.1f}" height="44" rx="16" fill="{fill}"/>'
            f'<text x="19" y="27" font-family="Bricolage" font-weight="500" font-size="15" fill="{tcol}">{esc(txt)}</text>'
            f"</g></g>"
        )
        y += 56

    defs = '<clipPath id="miniAv"><circle cx="52" cy="40" r="20"/></clipPath>'
    body = f"""
    <rect x="1.5" y="1.5" width="{W-3}" height="74" rx="17" fill="{CARD_INNER}"/>
    <line x1="1" y1="76" x2="{W-1}" y2="76" stroke="{BORDER}" stroke-width="1"/>
    <image href="data:image/png;base64,{av_b64}" x="32" y="20" width="40" height="40" clip-path="url(#miniAv)" preserveAspectRatio="xMidYMid slice"/>
    <circle cx="67" cy="54" r="5.5" fill="{SAGE}" stroke="{CARD_INNER}" stroke-width="2"/>
    <text x="86" y="36" font-family="Bricolage" font-weight="700" font-size="17" fill="{TEXT}">{esc(hdr_name)}</text>
    <text x="86" y="55" font-family="Fragment" font-size="12" fill="{SAGE}">{esc(hdr_sub)}</text>
    {"".join(bubbles_svg)}
    """
    return wrap_svg(W, H, body, "\n".join(css_parts), chars, defs)


# ==============================================================================
# CARD 3: TECH STACK — 36 tools on 3 tilted 3D rings with glossy cream 3D balls
# ==============================================================================
def render_tech_stack() -> str:
    W, H = 1280, 410
    chars: dict[tuple[str, int], set[str]] = {}
    rings = [
        ("FRONTEND & UI", TANGERINE, 225, 225, 1, [
            "typescript", "javascript", "react", "nextdotjs", "tailwindcss", "vite",
            "html5", "css", "framer", "threedotjs", "expo", "vercel",
        ]),
        ("BACKEND, DATA & AI", BUTTER, 640, 225, -1, [
            "python", "fastapi", "nodedotjs", "express", "postgresql", "supabase",
            "mongodb", "sqlite", "redis", "prisma", "anthropic", "openai",
        ]),
        ("CLOUD, SECURITY & DEVOPS", SAGE, 1055, 225, 1, [
            "docker", "cloudflare", "amazonaws", "linux", "git", "github",
            "githubactions", "stripe", "clerk", "langchain", "owasp", "playwright",
        ]),
    ]
    title = "TECH STACK · 36 TOOLS IN 3D ORBIT"
    add_chars(chars, "Bricolage", 700, title)
    for rt, _, _, _, _, _ in rings:
        add_chars(chars, "Fragment", 400, rt)

    defs = """
    <radialGradient id="creamBall" cx="35%" cy="30%" r="68%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="55%" stop-color="#EAE3D8"/>
      <stop offset="100%" stop-color="#B7AD9E"/>
    </radialGradient>
    <filter id="ballShadow" x="-30%" y="-30%" width="160%" height="160%">
      <feDropShadow dx="0" dy="6" stdDeviation="4" flood-color="#000000" flood-opacity="0.55"/>
    </filter>
    """

    ring_svgs = []
    for r_idx, (rtitle, rcol, rcx, rcy, direction, items) in enumerate(rings):
        rx, ry = 165, 58
        back_balls = []
        front_balls = []
        n = len(items)
        dur = 18 + r_idx * 3
        for i, key in enumerate(items):
            # Sample 12 keyframes around tilted ellipse for SMIL translate + scale + opacity
            pts_t = []
            pts_s = []
            pts_o = []
            steps = 12
            for st in range(steps + 1):
                theta = (2 * math.pi * (i / n)) + direction * (2 * math.pi * (st / steps))
                x = rcx + rx * math.cos(theta)
                y = rcy + ry * math.sin(theta)
                depth = (math.sin(theta) + 1.0) / 2.0  # 0 back, 1 front
                sc = 0.68 + 0.42 * depth
                op = 0.48 + 0.52 * depth
                pts_t.append(f"{x:.1f} {y:.1f}")
                pts_s.append(f"{sc:.2f}")
                pts_o.append(f"{op:.2f}")

            init_theta = 2 * math.pi * (i / n)
            ix = rcx + rx * math.cos(init_theta)
            iy = rcy + ry * math.sin(init_theta)
            is_front = math.sin(init_theta) >= 0

            anim = ""
            if not STATIC_MODE:
                anim = (
                    f'<animateTransform attributeName="transform" type="translate" values="{";".join(pts_t)}" dur="{dur}s" repeatCount="indefinite"/>'
                    f'<animate attributeName="opacity" values="{";".join(pts_o)}" dur="{dur}s" repeatCount="indefinite"/>'
                )
            sc0 = 0.68 + 0.42 * ((math.sin(init_theta) + 1.0) / 2.0)
            ball = (
                f'<g transform="translate({ix:.1f},{iy:.1f})" filter="url(#ballShadow)">{anim}'
                f'<g transform="scale({sc0:.2f})">'
                f'<circle r="21" fill="url(#creamBall)" stroke="#9C9284" stroke-width="0.9"/>'
                f'<ellipse cx="-6" cy="-8" rx="6" ry="3.5" fill="#FFFFFF" opacity="0.65" transform="rotate(-25 -6 -8)"/>'
                f'{icon_svg(key, 21, None, -10.5, -10.5)}'
                f"</g></g>"
            )
            (front_balls if is_front else back_balls).append(ball)

        ring_svgs.append(
            f'<text x="{rcx}" y="94" text-anchor="middle" font-family="Fragment" font-size="12" letter-spacing="1.5" fill="{rcol}">{esc(rtitle)}</text>'
            f'<g>{"".join(back_balls)}</g>'
            f'<ellipse cx="{rcx}" cy="{rcy}" rx="{rx}" ry="{ry}" fill="none" stroke="{rcol}" stroke-width="1.5" stroke-opacity="0.35" stroke-dasharray="4 5"/>'
            f'<g>{"".join(front_balls)}</g>'
        )

    body = f"""
    <text x="36" y="46" font-family="Bricolage" font-weight="700" font-size="18" fill="{TEXT}">{esc(title)}</text>
    {"".join(ring_svgs)}
    """
    return wrap_svg(W, H, body, "", chars, defs)


# ==============================================================================
# CARD 4A: GITHUB STATS (Isometric 3D bars + flipping gold 3D rank coin)
# ==============================================================================
def render_stats(data: dict[str, Any]) -> str:
    W, H = 630, 340
    chars: dict[tuple[str, int], set[str]] = {}
    title = "GITHUB STATS"
    metrics = [
        ("Commits", data["commits"], TANGERINE),
        ("Repos", data["repos"], BUTTER),
        ("PRs", data["prs"], SAGE),
        ("Issues", data["issues"], BLUSH),
        ("Stars", data["stars"], TANGERINE),
    ]
    score = data["commits"] * 0.4 + data["repos"] * 8 + data["prs"] * 6 + data["stars"] * 10
    rank = "S" if score >= 500 else "A+" if score >= 300 else "A" if score >= 180 else "A-" if score >= 100 else "B+" if score >= 50 else "B"

    add_chars(chars, "Bricolage", 700, title + rank + "0123456789")
    add_chars(chars, "Fragment", 400, "RANK" + "".join(m[0] for m in metrics) + "0123456789")

    bars = []
    base_y = 285
    for idx, (lbl, val, col) in enumerate(metrics):
        bx = 46 + idx * 78
        h = min(155, max(22, int(math.log10(max(1, val) + 1) * 58)))
        top_y = base_y - h
        bars.append(
            f'<g class="bar b{idx}">'
            f'<polygon points="{bx},{top_y} {bx+22},{top_y-11} {bx+44},{top_y} {bx+22},{top_y+11}" fill="{col}"/>'
            f'<polygon points="{bx},{top_y} {bx+22},{top_y+11} {bx+22},{base_y+11} {bx},{base_y}" fill="{col}" opacity="0.78"/>'
            f'<polygon points="{bx+44},{top_y} {bx+22},{top_y+11} {bx+22},{base_y+11} {bx+44},{base_y}" fill="{col}" opacity="0.52"/>'
            f'<text x="{bx+22}" y="{top_y-19}" text-anchor="middle" font-family="Bricolage" font-weight="700" font-size="14" fill="{TEXT}">{val}</text>'
            f'<text x="{bx+22}" y="{base_y+30}" text-anchor="middle" font-family="Fragment" font-size="11" fill="{MUTED}">{esc(lbl)}</text>'
            f"</g>"
        )

    defs = """
    <linearGradient id="goldCoin" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FFF2B2"/>
      <stop offset="45%" stop-color="#FFD45C"/>
      <stop offset="100%" stop-color="#C88A1E"/>
    </linearGradient>
    """
    css = """
    .coin{transform-box:fill-box;transform-origin:center;animation:coinFlip 6s ease-in-out infinite}
    @keyframes coinFlip{0%,72%{transform:scaleX(1)}84%{transform:scaleX(0.08)}96%,100%{transform:scaleX(1)}}
    .bar{transform-box:fill-box;transform-origin:bottom;animation:growBar 1.1s ease-out both}
    .b1{animation-delay:0.1s}.b2{animation-delay:0.2s}.b3{animation-delay:0.3s}.b4{animation-delay:0.4s}
    @keyframes growBar{from{transform:scaleY(0.05);opacity:0}to{transform:scaleY(1);opacity:1}}
    """
    body = f"""
    <text x="28" y="42" font-family="Bricolage" font-weight="700" font-size="17" fill="{TEXT}">{esc(title)}</text>
    <line x1="34" y1="292" x2="430" y2="292" stroke="{BORDER}" stroke-width="1"/>
    {"".join(bars)}
    <g transform="translate(525, 175)">
      <ellipse cx="0" cy="76" rx="44" ry="10" fill="#000" opacity="0.45"/>
      <g class="coin">
        <circle r="58" fill="url(#goldCoin)" stroke="#FFF2B2" stroke-width="2"/>
        <circle r="47" fill="none" stroke="#8C5A08" stroke-width="1.5" stroke-dasharray="4 3"/>
        <text x="0" y="13" text-anchor="middle" font-family="Bricolage" font-weight="800" font-size="42" fill="#181207">{esc(rank)}</text>
      </g>
      <text x="0" y="102" text-anchor="middle" font-family="Fragment" font-size="11" fill="{BUTTER}">RANK</text>
    </g>
    """
    return wrap_svg(W, H, body, css, chars, defs)


# ==============================================================================
# CARD 4B: MOST USED LANGUAGES (Tilted 3D donut with extruded walls + legend)
# ==============================================================================
def render_languages(data: dict[str, Any]) -> str:
    W, H = 630, 340
    chars: dict[tuple[str, int], set[str]] = {}
    title = "MOST USED LANGUAGES"
    langs = data["languages"][:5]
    total = max(1, sum(x[1] for x in langs))
    palette = [TANGERINE, BUTTER, SAGE, BLUSH, "#A29C94"]

    add_chars(chars, "Bricolage", 700, title)
    add_chars(chars, "Fragment", 400, "0123456789.%" + "".join(x[0] for x in langs))

    cx, cy, rx, ry, depth = 195, 175, 128, 74, 24
    irx, iry = 68, 39
    slices_svg = []
    legend_svg = []
    ang = -math.pi / 2

    for idx, (nm, sz, _) in enumerate(langs):
        frac = sz / total
        col = palette[idx % len(palette)]
        a0, a1 = ang, ang + frac * 2 * math.pi
        ang = a1
        large = 1 if (a1 - a0) > math.pi else 0

        x0, y0 = cx + rx * math.cos(a0), cy + ry * math.sin(a0)
        x1, y1 = cx + rx * math.cos(a1), cy + ry * math.sin(a1)
        ix0, iy0 = cx + irx * math.cos(a1), cy + iry * math.sin(a1)
        ix1, iy1 = cx + irx * math.cos(a0), cy + iry * math.sin(a0)

        top_path = (
            f"M {x0:.1f} {y0:.1f} A {rx} {ry} 0 {large} 1 {x1:.1f} {y1:.1f} "
            f"L {ix0:.1f} {iy0:.1f} A {irx} {iry} 0 {large} 0 {ix1:.1f} {iy1:.1f} Z"
        )
        wall_path = (
            f"M {x0:.1f} {y0:.1f} A {rx} {ry} 0 {large} 1 {x1:.1f} {y1:.1f} "
            f"L {x1:.1f} {y1+depth:.1f} A {rx} {ry} 0 {large} 0 {x0:.1f} {y0+depth:.1f} Z"
        )
        cls = "top-slice" if idx == 0 else "slice"
        slices_svg.append(
            f'<g class="{cls}">'
            f'<path d="{wall_path}" fill="{col}" opacity="0.55"/>'
            f'<path d="{top_path}" fill="{col}" stroke="{BG}" stroke-width="1.2"/>'
            f"</g>"
        )

        ly = 104 + idx * 42
        pct = f"{frac * 100:.1f}%"
        legend_svg.append(
            f'<g transform="translate(385,{ly})">'
            f'<rect width="12" height="12" rx="3" fill="{col}"/>'
            f'<text x="20" y="11" font-family="Fragment" font-size="13" fill="{TEXT}">{esc(nm)}</text>'
            f'<text x="210" y="11" text-anchor="end" font-family="Fragment" font-size="13" fill="{MUTED}">{pct}</text>'
            f"</g>"
        )

    css = """
    .top-slice{animation:liftSlice 4.5s ease-in-out infinite}
    @keyframes liftSlice{0%,20%,100%{transform:translateY(0)}50%,70%{transform:translateY(-10px)}}
    """
    body = f"""
    <text x="28" y="42" font-family="Bricolage" font-weight="700" font-size="17" fill="{TEXT}">{esc(title)}</text>
    {"".join(slices_svg)}
    {"".join(legend_svg)}
    """
    return wrap_svg(W, H, body, css, chars)


# ==============================================================================
# CARD 5: STREAK CARD (Total, Current with flame + ring, Longest + date ranges)
# ==============================================================================
def render_streak(data: dict[str, Any]) -> str:
    W, H = 1280, 210
    chars: dict[tuple[str, int], set[str]] = {}
    days = data["days"]

    # Compute current & longest streaks
    longest = cur_run = 0
    l_start = l_end = c_start = c_end = days[0]["date"]
    r_start = days[0]["date"]
    for d in days:
        if d["contributionCount"] > 0:
            if cur_run == 0:
                r_start = d["date"]
            cur_run += 1
            if cur_run > longest:
                longest = cur_run
                l_start, l_end = r_start, d["date"]
        else:
            cur_run = 0
    # Trailing current streak
    current = 0
    for d in reversed(days):
        if d["contributionCount"] > 0:
            if current == 0:
                c_end = d["date"]
            c_start = d["date"]
            current += 1
        elif current > 0:
            break

    total_str = str(data["total_contributions"])
    cur_str = str(current)
    long_str = str(longest)
    r_total = f"{days[0]['date']} — Present"
    r_cur = f"{c_start} — {c_end}" if current else "No active streak"
    r_long = f"{l_start} — {l_end}"

    for s in [total_str, cur_str, long_str, "Total Contributions", "Current Streak", "Longest Streak", r_total, r_cur, r_long]:
        add_chars(chars, "Bricolage", 800, s)
        add_chars(chars, "Bricolage", 700, s)
        add_chars(chars, "Fragment", 400, s)

    css = """
    .flame{transform-box:fill-box;transform-origin:bottom center;animation:flicker 1.4s ease-in-out infinite}
    @keyframes flicker{0%,100%{transform:scale(1) rotate(-2deg)}50%{transform:scale(1.1) rotate(3deg)}}
    """
    ring_circ = 2 * math.pi * 46
    dash = ring_circ * min(1.0, max(0.15, current / max(1, longest)))
    body = f"""
    <line x1="426" y1="32" x2="426" y2="178" stroke="{BORDER}" stroke-width="1"/>
    <line x1="853" y1="32" x2="853" y2="178" stroke="{BORDER}" stroke-width="1"/>

    <g transform="translate(213,0)" text-anchor="middle">
      <text y="88" font-family="Bricolage" font-weight="800" font-size="44" fill="{TEXT}">{total_str}</text>
      <text y="122" font-family="Bricolage" font-weight="700" font-size="16" fill="{BUTTER}">Total Contributions</text>
      <text y="148" font-family="Fragment" font-size="12" fill="{MUTED}">{esc(r_total)}</text>
    </g>

    <g transform="translate(640,0)" text-anchor="middle">
      <circle cx="0" cy="84" r="46" fill="none" stroke="{BORDER}" stroke-width="5"/>
      <circle cx="0" cy="84" r="46" fill="none" stroke="{TANGERINE}" stroke-width="5" stroke-dasharray="{dash:.1f} {ring_circ:.1f}" stroke-linecap="round" transform="rotate(-90 0 84)"/>
      <path class="flame" d="M0,22 C6,30 10,36 7,44 C5,49 -5,49 -7,44 C-10,36 -5,30 0,22 Z" fill="{TANGERINE}"/>
      <text y="98" font-family="Bricolage" font-weight="800" font-size="36" fill="{TEXT}">{cur_str}</text>
      <text y="156" font-family="Bricolage" font-weight="700" font-size="16" fill="{TANGERINE}">Current Streak</text>
      <text y="178" font-family="Fragment" font-size="12" fill="{MUTED}">{esc(r_cur)}</text>
    </g>

    <g transform="translate(1066,0)" text-anchor="middle">
      <text y="88" font-family="Bricolage" font-weight="800" font-size="44" fill="{TEXT}">{long_str}</text>
      <text y="122" font-family="Bricolage" font-weight="700" font-size="16" fill="{SAGE}">Longest Streak</text>
      <text y="148" font-family="Fragment" font-size="12" fill="{MUTED}">{esc(r_long)}</text>
    </g>
    """
    return wrap_svg(W, H, body, css, chars)


# ==============================================================================
# CARD 6: CONTRIBUTION TETRIS (53x7 dropping grid + overhead gantry crane + sweep)
# ==============================================================================
def render_tetris(data: dict[str, Any]) -> str:
    W, H = 1280, 325
    chars: dict[tuple[str, int], set[str]] = {}
    weeks = data["weeks"][-53:]
    max_c = max(1, max(d["contributionCount"] for w in weeks for d in w["contributionDays"]))
    busiest = max((d for w in weeks for d in w["contributionDays"]), key=lambda x: x["contributionCount"])

    title = "CONTRIBUTION TETRIS"
    peak_lbl = f"Peak: {busiest['contributionCount']} on {busiest['date']}"
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    add_chars(chars, "Bricolage", 700, title)
    add_chars(chars, "Fragment", 400, peak_lbl + "MonWedFriLessMore" + "".join(months))

    gx0, gy0, step, sz = 78, 122, 21.6, 16.5
    cells = []
    peak_xy = (gx0, gy0)
    month_labels = []
    last_m = None

    for wi, w in enumerate(weeks):
        first_date = w["contributionDays"][0]["date"]
        m_num = int(first_date[5:7])
        if m_num != last_m and wi < 51:
            month_labels.append(f'<text x="{gx0 + wi*step:.1f}" y="110" font-family="Fragment" font-size="10.5" fill="{MUTED}">{months[m_num-1]}</text>')
            last_m = m_num
        delay = wi * 0.14
        for di, d in enumerate(w["contributionDays"]):
            cx = gx0 + wi * step
            cy = gy0 + di * step
            col = heat_color(d["contributionCount"], max_c)
            is_today = (wi == len(weeks) - 1 and di == len(w["contributionDays"]) - 1)
            if d["date"] == busiest["date"]:
                peak_xy = (cx, cy)
            cls = "tcell today" if is_today else "tcell"
            cells.append(
                f'<rect class="{cls}" x="{cx:.1f}" y="{cy:.1f}" width="{sz}" height="{sz}" rx="3.5" '
                f'fill="{col}" style="animation-delay:{delay:.2f}s"/>'
            )

    css = f"""
    .tcell{{animation:dropLoop 16s cubic-bezier(.22,1,.36,1) infinite;transform-box:fill-box;transform-origin:center}}
    @keyframes dropLoop{{
      0%{{transform:translateY(-68px);opacity:0}}
      8%{{transform:translateY(3px);opacity:1}}
      11%,78%{{transform:translateY(0);opacity:1}}
      88%{{transform:scale(1.25);opacity:0.4}}
      94%,100%{{transform:scale(0);opacity:0}}
    }}
    .crane{{animation:craneMove 16s linear infinite}}
    @keyframes craneMove{{
      0%{{transform:translateX({gx0}px)}}
      48%{{transform:translateX({gx0 + 52*step:.1f}px)}}
      82%{{transform:translateX({gx0 + 52*step:.1f}px)}}
      100%{{transform:translateX({gx0}px)}}
    }}
    .today{{stroke:{TANGERINE};stroke-width:1.8}}
    """
    legend = []
    for i, c in enumerate(HEAT):
        legend.append(f'<rect x="{1070 + i*20}" y="286" width="14" height="14" rx="3" fill="{c}"/>')

    body = f"""
    <text x="36" y="42" font-family="Bricolage" font-weight="700" font-size="18" fill="{TEXT}">{esc(title)}</text>
    <g transform="translate(1014, 20)">
      <rect width="230" height="26" rx="8" fill="{CARD_INNER}" stroke="{TANGERINE}" stroke-width="1"/>
      <text x="115" y="17" text-anchor="middle" font-family="Fragment" font-size="11" fill="{BUTTER}">{esc(peak_lbl)}</text>
    </g>

    <!-- Gantry rail & yellow crane trolley -->
    <line x1="68" y1="68" x2="1228" y2="68" stroke="{BORDER}" stroke-width="3"/>
    <g class="crane" transform="translate(360, 0)">
      <rect x="-14" y="58" width="28" height="14" rx="3" fill="{BUTTER}"/>
      <line x1="0" y1="72" x2="0" y2="90" stroke="{MUTED}" stroke-width="1.5"/>
      <path d="M-7,90 L0,97 L7,90" fill="none" stroke="{TANGERINE}" stroke-width="2"/>
      <rect x="-6" y="94" width="12" height="12" rx="2" fill="{TANGERINE}"/>
    </g>

    {"".join(month_labels)}
    <text x="36" y="{gy0 + 1*step + 12:.1f}" font-family="Fragment" font-size="10.5" fill="{MUTED}">Mon</text>
    <text x="36" y="{gy0 + 3*step + 12:.1f}" font-family="Fragment" font-size="10.5" fill="{MUTED}">Wed</text>
    <text x="36" y="{gy0 + 5*step + 12:.1f}" font-family="Fragment" font-size="10.5" fill="{MUTED}">Fri</text>
    {"".join(cells)}
    <text x="1032" y="297" font-family="Fragment" font-size="11" fill="{MUTED}">Less</text>
    {"".join(legend)}
    <text x="1196" y="297" font-family="Fragment" font-size="11" fill="{MUTED}">More</text>
    """
    return wrap_svg(W, H, body, css, chars)


# ==============================================================================
# CARD 7: 60-DAY CONTRIBUTION ACTIVITY (3D extruded ribbon + animateMotion dot)
# ==============================================================================
def render_ribbon(data: dict[str, Any]) -> str:
    W, H = 1280, 285
    chars: dict[tuple[str, int], set[str]] = {}
    last60 = data["days"][-60:]
    max_c = max(1, max(d["contributionCount"] for d in last60))
    peak = max(last60, key=lambda d: d["contributionCount"])
    title = "CONTRIBUTION ACTIVITY · LAST 60 DAYS"
    peak_txt = f"Peak {peak['contributionCount']} ({peak['date']})"
    add_chars(chars, "Bricolage", 700, title)
    add_chars(chars, "Fragment", 400, peak_txt + "60d agoToday")

    x0, y_base, span_x, max_h = 68, 238, 1140, 140
    pts = []
    for i, d in enumerate(last60):
        px = x0 + (i / 59.0) * span_x
        py = y_base - (d["contributionCount"] / max_c) * max_h
        pts.append((px, py, d["contributionCount"]))

    ridge_path = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
    front_poly = ridge_path + f" L {x0 + span_x:.1f},{y_base} L {x0:.1f},{y_base} Z"

    # 3D roof quads shaded butter to tangerine by height
    roof_quads = []
    dx, dy = 14, -12
    for i in range(len(pts) - 1):
        ax, ay, ac = pts[i]
        bx, by, bc = pts[i + 1]
        ratio = ((ac + bc) / 2.0) / max_c
        col = TANGERINE if ratio > 0.55 else BUTTER if ratio > 0.25 else SAGE
        roof_quads.append(
            f'<polygon points="{ax:.1f},{ay:.1f} {bx:.1f},{by:.1f} {bx+dx:.1f},{by+dy:.1f} {ax+dx:.1f},{ay+dy:.1f}" '
            f'fill="{col}" opacity="0.88"/>'
        )

    peak_i = max(range(len(pts)), key=lambda i: pts[i][2])
    pkx, pky, _ = pts[peak_i]

    defs = f"""
    <linearGradient id="ribFront" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{TANGERINE}" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="{BG}" stop-opacity="0.1"/>
    </linearGradient>
    """
    dot_anim = "" if STATIC_MODE else f'<animateMotion dur="7s" repeatCount="indefinite" path="{ridge_path}"/>'
    body = f"""
    <text x="36" y="42" font-family="Bricolage" font-weight="700" font-size="18" fill="{TEXT}">{esc(title)}</text>
    <line x1="{x0}" y1="{y_base}" x2="{x0+span_x}" y2="{y_base}" stroke="{BORDER}" stroke-width="1"/>
    <line x1="{x0}" y1="{y_base-46}" x2="{x0+span_x}" y2="{y_base-46}" stroke="{BORDER}" stroke-width="0.8" stroke-dasharray="4 6"/>
    <line x1="{x0}" y1="{y_base-92}" x2="{x0+span_x}" y2="{y_base-92}" stroke="{BORDER}" stroke-width="0.8" stroke-dasharray="4 6"/>
    <path d="{front_poly}" fill="url(#ribFront)"/>
    {"".join(roof_quads)}
    <path d="{ridge_path}" fill="none" stroke="{BUTTER}" stroke-width="2.2"/>
    <circle r="5.5" fill="{TEXT}" stroke="{TANGERINE}" stroke-width="2.5">{dot_anim}</circle>
    <g transform="translate({min(1060, max(80, pkx - 75)):.1f}, {max(54, pky - 42):.1f})">
      <rect width="175" height="24" rx="7" fill="{CARD_INNER}" stroke="{BUTTER}" stroke-width="1"/>
      <text x="87.5" y="16" text-anchor="middle" font-family="Fragment" font-size="10.5" fill="{BUTTER}">{esc(peak_txt)}</text>
    </g>
    <text x="{x0}" y="264" font-family="Fragment" font-size="11" fill="{MUTED}">60d ago</text>
    <text x="{x0+span_x}" y="264" text-anchor="end" font-family="Fragment" font-size="11" fill="{MUTED}">Today</text>
    """
    return wrap_svg(W, H, body, "", chars, defs)


# ==============================================================================
# CARD 8: TROPHY CABINET — 7 auto-ranked 3D metal trophies on pedestals
# ==============================================================================
def render_trophies(data: dict[str, Any]) -> str:
    W, H = 1280, 270
    chars: dict[tuple[str, int], set[str]] = {}
    title = "TROPHY CABINET"
    specs = [
        ("Commits", data["commits"], 500, 150),
        ("Stars", data["stars"], 50, 10),
        ("PRs", data["prs"], 50, 15),
        ("Repos", data["repos"], 20, 8),
        ("Followers", data["followers"], 50, 10),
        ("Issues", data["issues"], 30, 10),
        ("Years", data["years"], 4, 2),
    ]
    add_chars(chars, "Bricolage", 700, title + "SAB+0123456789")
    add_chars(chars, "Fragment", 400, "GoldSilverBronze0123456789" + "".join(s[0] for s in specs))

    defs = """
    <linearGradient id="metalGold" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#A66D12"/><stop offset="50%" stop-color="#FFE694"/><stop offset="100%" stop-color="#A66D12"/>
    </linearGradient>
    <linearGradient id="metalSilver" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#6B7280"/><stop offset="50%" stop-color="#F1F5F9"/><stop offset="100%" stop-color="#6B7280"/>
    </linearGradient>
    <linearGradient id="metalBronze" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#7C3F1D"/><stop offset="50%" stop-color="#F2B28C"/><stop offset="100%" stop-color="#7C3F1D"/>
    </linearGradient>
    <linearGradient id="spot" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FFD45C" stop-opacity="0.16"/><stop offset="100%" stop-color="#FFD45C" stop-opacity="0"/>
    </linearGradient>
    """
    css = ".cup{animation:floatCup 3.2s ease-in-out infinite}@keyframes floatCup{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}"

    items = []
    for i, (lbl, val, gold_t, silv_t) in enumerate(specs):
        tx = 96 + i * 181
        if val >= gold_t:
            grad, rank, tier = "metalGold", "S", "Gold"
        elif val >= silv_t:
            grad, rank, tier = "metalSilver", "A", "Silver"
        else:
            grad, rank, tier = "metalBronze", "B", "Bronze"
        pct = min(1.0, val / max(1, gold_t))
        items.append(
            f'<g transform="translate({tx}, 68)">'
            f'<polygon points="-28,0 28,0 56,140 -56,140" fill="url(#spot)"/>'
            f'<g class="cup" style="animation-delay:{i*0.22:.2f}s">'
            f'<path d="M-24,22 L24,22 L17,64 C14,76 -14,76 -17,64 Z" fill="url(#{grad})"/>'
            f'<rect x="-5" y="72" width="10" height="16" fill="url(#{grad})"/>'
            f'<rect x="-18" y="88" width="36" height="8" rx="3" fill="url(#{grad})"/>'
            f'<text x="0" y="54" text-anchor="middle" font-family="Bricolage" font-weight="700" font-size="22" fill="#14110B">{rank}</text>'
            f"</g>"
            f'<ellipse cx="0" cy="116" rx="38" ry="8" fill="#23262C" stroke="{BORDER}"/>'
            f'<text x="0" y="142" text-anchor="middle" font-family="Fragment" font-size="12" fill="{TEXT}">{esc(lbl)}</text>'
            f'<text x="0" y="159" text-anchor="middle" font-family="Fragment" font-size="11" fill="{MUTED}">{val} · {tier}</text>'
            f'<rect x="-42" y="170" width="84" height="5" rx="2.5" fill="#23262C"/>'
            f'<rect x="-42" y="170" width="{84*pct:.1f}" height="5" rx="2.5" fill="{TANGERINE if tier=="Gold" else BUTTER if tier=="Silver" else BLUSH}"/>'
            f"</g>"
        )

    body = f'<text x="36" y="42" font-family="Bricolage" font-weight="700" font-size="18" fill="{TEXT}">{esc(title)}</text>{"".join(items)}'
    return wrap_svg(W, H, body, css, chars, defs)


# ==============================================================================
# CARD 9: GITHUB ACHIEVEMENTS (Hexagon badges + original glyphs + tier chips)
# ==============================================================================
def render_achievements(data: dict[str, Any]) -> str:
    W, H = 1280, 225
    chars: dict[tuple[str, int], set[str]] = {}
    title = "GITHUB ACHIEVEMENTS"
    achs = data["achievements"][:5]
    add_chars(chars, "Bricolage", 700, title)
    add_chars(chars, "Fragment", 400, "".join(a[0] + a[1] for a in achs))

    css = ".hex{transform-box:fill-box;transform-origin:center;animation:hexSpin 8s ease-in-out infinite}@keyframes hexSpin{0%,82%,100%{transform:scaleX(1)}91%{transform:scaleX(0.08)}}"
    badges = []
    spacing = (W - 140) / max(1, len(achs))
    for i, (nm, tier, col) in enumerate(achs):
        bx = 70 + spacing * (i + 0.5)
        badges.append(
            f'<g transform="translate({bx:.1f}, 116)">'
            f'<g class="hex" style="animation-delay:{i*0.9:.1f}s">'
            f'<polygon points="0,-48 42,-24 42,24 0,48 -42,24 -42,-24" fill="{CARD_INNER}" stroke="{col}" stroke-width="2.4"/>'
            f'<polygon points="0,-20 17,12 -17,12" fill="none" stroke="{col}" stroke-width="2.2"/>'
            f'<circle cx="0" cy="-2" r="4" fill="{col}"/>'
            f'<rect x="16" y="-44" width="30" height="20" rx="10" fill="{col}"/>'
            f'<text x="31" y="-30" text-anchor="middle" font-family="Fragment" font-size="11" fill="#0F1012">{esc(tier)}</text>'
            f"</g>"
            f'<text x="0" y="76" text-anchor="middle" font-family="Fragment" font-size="12" fill="{TEXT}">{esc(nm)}</text>'
            f"</g>"
        )
    body = f'<text x="36" y="42" font-family="Bricolage" font-weight="700" font-size="18" fill="{TEXT}">{esc(title)}</text>{"".join(badges)}'
    return wrap_svg(W, H, body, css, chars)


# ==============================================================================
# CARD 10: 4 SOLID-COLOUR AI-NATIVE & SECURITY PROOF CARDS
# ==============================================================================
def render_proof_cards() -> str:
    W, H = 1280, 240
    chars: dict[tuple[str, int], set[str]] = {}
    cards = [
        ("Claude Code & Cursor", "40% Faster", "Parallel agent loops & strict TS", "anthropic", TANGERINE, 0.92),
        ("Playwright E2E Gates", "-35% Defects", "Pre-merge checkout & auth suites", "playwright", BLUSH, 0.88),
        ("OWASP / Red Team", "25+ Triaged", "10+ assessments & diff auditing", "owasp", SAGE, 0.85),
        ("Production Apps", "5+ Shipped", "Stripe, Clerk, Express & Convex", "vercel", BUTTER, 0.95),
    ]
    add_chars(chars, "Bricolage", 800, "".join(c[1] for c in cards))
    add_chars(chars, "Bricolage", 700, "".join(c[0] for c in cards))
    add_chars(chars, "Fragment", 400, "".join(c[2] for c in cards))

    css = ".pcard{animation:gentleFloat 4s ease-in-out infinite}@keyframes gentleFloat{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}"
    blocks = []
    for i, (t, stat, sub, ikey, bgc, pct) in enumerate(cards):
        x = 24 + i * 310
        blocks.append(
            f'<g class="pcard" transform="translate({x}, 24)" style="animation-delay:{i*0.35:.2f}s">'
            f'<rect width="292" height="192" rx="16" fill="{bgc}"/>'
            f'{icon_svg(ikey, 110, "#0F1012", 185, 76, 0.12)}'
            f'<text x="20" y="38" font-family="Bricolage" font-weight="700" font-size="16" fill="#0F1012">{esc(t)}</text>'
            f'<text x="20" y="96" font-family="Bricolage" font-weight="800" font-size="34" fill="#0F1012">{esc(stat)}</text>'
            f'<text x="20" y="132" font-family="Fragment" font-size="11.5" fill="#1F2124">{esc(sub)}</text>'
            f'<rect x="20" y="160" width="252" height="7" rx="3.5" fill="#0F1012" opacity="0.18"/>'
            f'<rect x="20" y="160" width="{252*pct:.1f}" height="7" rx="3.5" fill="#0F1012" opacity="0.75"/>'
            f"</g>"
        )
    return wrap_svg(W, H, "".join(blocks), css, chars)


# ==============================================================================
# CARD 11: FOUR SOLID-COLOUR CLICKABLE PROJECT CARDS (630x185 each)
# ==============================================================================
def render_project_card(proj: dict[str, Any]) -> str:
    W, H = 630, 185
    chars: dict[tuple[str, int], set[str]] = {}
    add_chars(chars, "Bricolage", 800, proj["name"])
    add_chars(chars, "Bricolage", 500, proj["line1"] + proj["line2"])
    add_chars(chars, "Fragment", 400, proj["badge"] + proj["lang"])

    chips = []
    for i, k in enumerate(proj["icons"]):
        chips.append(
            f'<g transform="translate({140 + i*34}, 136)">'
            f'<rect width="28" height="28" rx="8" fill="#0F1012" opacity="0.14"/>'
            f'{icon_svg(k, 16, "#0F1012", 6, 6)}'
            f"</g>"
        )
    body = f"""
    <rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="18" fill="{proj['color']}"/>
    <text x="26" y="46" font-family="Bricolage" font-weight="800" font-size="24" fill="#0F1012">{esc(proj['name'])}</text>
    <rect x="{W - 110}" y="22" width="84" height="24" rx="12" fill="#0F1012" opacity="0.14"/>
    <text x="{W - 68}" y="38" text-anchor="middle" font-family="Fragment" font-size="11" fill="#0F1012">{esc(proj['badge'])}</text>
    <text x="26" y="82" font-family="Bricolage" font-weight="500" font-size="14.5" fill="#181A1D">{esc(proj['line1'])}</text>
    <text x="26" y="104" font-family="Bricolage" font-weight="500" font-size="14.5" fill="#181A1D">{esc(proj['line2'])}</text>
    <rect x="26" y="138" width="102" height="24" rx="12" fill="#0F1012"/>
    <text x="77" y="154" text-anchor="middle" font-family="Fragment" font-size="11.5" fill="{proj['color']}">{esc(proj['lang'])}</text>
    {"".join(chips)}
    """
    return wrap_svg(W, H, body, "", chars)


# ==============================================================================
# CARD 12: LINK BUTTONS (7 buttons) + MONOSPACE TYPEWRITER FOOTER
# ==============================================================================
def render_link_button(label: str, ikey: str, accent: str) -> str:
    W, H = 180, 56
    chars: dict[tuple[str, int], set[str]] = {}
    add_chars(chars, "Fragment", 400, label)
    css = ".ul{animation:glow 3s ease-in-out infinite}@keyframes glow{0%,100%{opacity:0.45}50%{opacity:1}}"
    body = f"""
    {icon_svg(ikey, 20, accent, 20, 18)}
    <text x="50" y="33" font-family="Fragment" font-size="13.5" fill="{TEXT}">{esc(label)}</text>
    <rect class="ul" x="18" y="48" width="{W-36}" height="2.5" rx="1.2" fill="{accent}"/>
    """
    return wrap_svg(W, H, body, css, chars)


def render_footer() -> str:
    W, H = 1280, 74
    chars: dict[tuple[str, int], set[str]] = {}
    msg = "Thanks for stopping by — let's build something that scales."
    add_chars(chars, "Fragment", 400, msg)
    tw = measure_text(msg, "Fragment", 400, 16)
    sx = (W - tw) / 2.0
    css = (
        f".fcur{{animation:fblink 0.9s steps(2,end) infinite}}"
        f"@keyframes fblink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}"
    )
    body = f"""
    <text x="{sx:.1f}" y="43" font-family="Fragment" font-size="16" fill="{MUTED}">{esc(msg)}</text>
    <rect class="fcur" x="{sx + tw + 6:.1f}" y="27" width="9" height="19" rx="2" fill="{TANGERINE}"/>
    """
    return wrap_svg(W, H, body, css, chars)


def main() -> None:
    CARDS_DIR.mkdir(parents=True, exist_ok=True)
    load_icons()
    data = fetch_github_data()
    avatar_bytes = load_avatar_bytes()

    outputs = {
        "01-header.svg": render_header(data, avatar_bytes),
        "02-about-chat.svg": render_about_chat(avatar_bytes),
        "03-tech-stack.svg": render_tech_stack(),
        "04a-stats.svg": render_stats(data),
        "04b-languages.svg": render_languages(data),
        "05-streak.svg": render_streak(data),
        "06-tetris.svg": render_tetris(data),
        "07-ribbon.svg": render_ribbon(data),
        "08-trophies.svg": render_trophies(data),
        "09-achievements.svg": render_achievements(data),
        "10-proof-cards.svg": render_proof_cards(),
        "13-footer.svg": render_footer(),
    }

    projects = [
        ("11a-project-sportsfolio.svg", {
            "name": "Sportsfolio Store", "badge": "Live Prod", "lang": "TypeScript", "color": TANGERINE,
            "line1": "Commercial e-commerce storefront with Clerk authentication",
            "line2": "and Stripe checkout + automated order lifecycle.",
            "icons": ["nextdotjs", "nodedotjs", "stripe", "clerk", "playwright"],
        }),
        ("11b-project-starline.svg", {
            "name": "Starline Medias", "badge": "Live Prod", "lang": "TypeScript", "color": BLUSH,
            "line1": "Commercial studio platform built on React 19, Vite, Express",
            "line2": "inquiry API, custom admin auth, and real-time Convex CMS.",
            "icons": ["react", "express", "tailwindcss", "threedotjs", "vercel"],
        }),
        ("11c-project-bus.svg", {
            "name": "School Bus Tracker", "badge": "Public", "lang": "TypeScript", "color": SAGE,
            "line1": "Cross-platform real-time GPS tracker using Kalman filtering,",
            "line2": "polyline snapping, and Supabase/PostGIS across 3 portals.",
            "icons": ["react", "expo", "supabase", "postgresql", "playwright"],
        }),
        ("11d-project-secmon.svg", {
            "name": "AI Security Monitor", "badge": "Public", "lang": "Python", "color": BUTTER,
            "line1": "Automated SSL/TLS + OWASP ZAP scanner with AI remediation",
            "line2": "guidance and <30s webhook alerts in FastAPI + Docker.",
            "icons": ["python", "fastapi", "postgresql", "owasp", "docker"],
        }),
    ]
    for fn, pr in projects:
        outputs[fn] = render_project_card(pr)

    buttons = [
        ("12-btn-email.svg", "Email", "gmail", TANGERINE),
        ("12-btn-linkedin.svg", "LinkedIn", "linkedin", BUTTER),
        ("12-btn-github.svg", "GitHub", "github", SAGE),
        ("12-btn-sportsfolio.svg", "Sportsfolio", "vercel", BLUSH),
        ("12-btn-starline.svg", "Starline", "vercel", TANGERINE),
        ("12-btn-repos.svg", "All Repos", "git", BUTTER),
        ("12-btn-resume.svg", "Resume", "markdown", SAGE),
    ]
    for fn, lbl, ikey, acc in buttons:
        outputs[fn] = render_link_button(lbl, ikey, acc)

    for fn, svg in outputs.items():
        (CARDS_DIR / fn).write_text(svg, encoding="utf-8")
    print(f"Generated {len(outputs)} SVG cards in {CARDS_DIR} (STATIC={STATIC_MODE}, sample={data['is_sample']})")


if __name__ == "__main__":
    main()
