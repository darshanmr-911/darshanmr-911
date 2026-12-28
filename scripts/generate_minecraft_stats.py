#!/usr/bin/env python3
"""Fetch live GitHub stats & generate Minecraft-themed SVG scoreboards."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "assets"
GITHUB_USER = os.environ.get("GITHUB_USER", "darshanmr-911")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
MONO_FONT = "'Courier New', 'Lucida Console', monospace"

LANG_COLORS = {
    "Python": ("#3B82F6", "#93C5FD"),
    "C++": ("#F43F5E", "#FDA4AF"),
    "C": ("#94A3B8", "#E2E8F0"),
    "Dart": ("#06B6D4", "#67E8F9"),
    "HTML": ("#F97316", "#FDBA74"),
    "CSS": ("#8B5CF6", "#C4B5FD"),
    "JavaScript": ("#EAB308", "#FEF08A"),
    "TypeScript": ("#2563EB", "#93C5FD"),
    "Java": ("#EA580C", "#FDBA74"),
    "R": ("#0EA5E9", "#7DD3FC"),
    "Shell": ("#22C55E", "#86EFAC"),
    "Swift": ("#FB923C", "#FED7AA"),
    "Jupyter Notebook": ("#D97706", "#FCD34D"),
    "Other": ("#64748B", "#CBD5E1"),
}

FALLBACK_STREAK = {
    "total": "1,113",
    "total_range": "Aug 29, 2023 - Present",
    "current": "10",
    "current_range": "Dec 19 - Dec 28",
    "longest": "26",
    "longest_range": "Apr 14 - May 9",
}


def xml_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def http_get(url: str, accept: str = "application/vnd.github+json") -> tuple[bytes, dict]:
    headers = {"User-Agent": "minecraft-readme-stats", "Accept": accept}
    if GITHUB_TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(), {k.lower(): v for k, v in resp.headers.items()}


def fetch_github_json(url: str) -> tuple[object, dict]:
    raw, headers = http_get(url)
    return json.loads(raw.decode("utf-8")), headers


def fetch_graphql_contributions(user: str, created_year: int) -> dict | None:
    if not GITHUB_TOKEN:
        return None
    today = dt.date.today()
    days: list[tuple[dt.date, int]] = []
    total_all = 0
    for year in range(created_year, today.year + 1):
        frm = f"{year}-01-01T00:00:00Z"
        to = f"{year}-12-31T23:59:59Z"
        query = (
            "query($login:String!,$from:DateTime!,$to:DateTime!){"
            "user(login:$login){contributionsCollection(from:$from,to:$to){"
            "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"
        )
        payload = json.dumps(
            {"query": query, "variables": {"login": user, "from": frm, "to": to}}
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Authorization": f"Bearer {GITHUB_TOKEN}",
                "User-Agent": "minecraft-readme-stats",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if "errors" in data or not data.get("data", {}).get("user"):
            return None
        cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        total_all += cal["totalContributions"]
        for week in cal["weeks"]:
            for d in week["contributionDays"]:
                date_obj = dt.date.fromisoformat(d["date"])
                if date_obj <= today:
                    days.append((date_obj, d["contributionCount"]))

    if not days:
        return None
    days.sort(key=lambda x: x[0])

    def fmt_short(d: dt.date) -> str:
        return d.strftime("%b %-d")

    def fmt_long(d: dt.date) -> str:
        return d.strftime("%b %-d, %Y")

    first_active = next((d for d, c in days if c > 0), days[0][0])

    # Longest streak
    best_len = 0
    best_start = best_end = None
    run_len = 0
    run_start = None
    prev_d = None
    for d, c in days:
        if c > 0:
            if prev_d and (d - prev_d).days == 1 and run_len > 0:
                run_len += 1
            else:
                run_len = 1
                run_start = d
            if run_len > best_len:
                best_len = run_len
                best_start = run_start
                best_end = d
        else:
            run_len = 0
            run_start = None
        prev_d = d

    # Current streak (walk backward from today; allow today==0 if yesterday>0)
    day_map = dict(days)
    cursor = today
    if day_map.get(cursor, 0) == 0 and day_map.get(cursor - dt.timedelta(days=1), 0) > 0:
        cursor = cursor - dt.timedelta(days=1)
    cur_end = cursor
    cur_len = 0
    while day_map.get(cursor, 0) > 0:
        cur_len += 1
        cursor = cursor - dt.timedelta(days=1)
    cur_start = cursor + dt.timedelta(days=1) if cur_len > 0 else today

    return {
        "total": f"{total_all:,}",
        "total_range": f"{fmt_long(first_active)} - Present",
        "current": f"{cur_len:,}",
        "current_range": f"{fmt_short(cur_start)} - {fmt_short(cur_end)}" if cur_len > 0 else fmt_short(today),
        "longest": f"{best_len:,}",
        "longest_range": f"{fmt_short(best_start)} - {fmt_short(best_end)}" if best_start and best_end else "—",
    }


def fetch_streak_fallback(user: str) -> dict:
    try:
        raw, _ = http_get(
            f"https://streak-stats.demolab.com/?user={user}",
            accept="image/svg+xml,text/plain,*/*",
        )
        svg = raw.decode("utf-8", errors="replace")
        # Extract non-empty text contents in order
        texts = [re.sub(r"<[^>]+>", "", m).strip() for m in re.findall(r"<text[^>]*>(.*?)</text>", svg, re.S)]
        texts = [t for t in texts if t]
        # Expected tokens contain: total number, 'Total Contributions', total range,
        # current number, 'Current Streak', current range, longest number, 'Longest Streak', longest range
        def is_num(val: str) -> bool:
            return bool(re.fullmatch(r"\d[\d,]*", val.strip()))

        t_val = t_rng = c_val = c_rng = l_val = l_rng = None
        for i, t in enumerate(texts):
            low = t.lower()
            if "total contributions" in low:
                if i > 0 and is_num(texts[i - 1]):
                    t_val = texts[i - 1]
                if i + 1 < len(texts):
                    t_rng = texts[i + 1]
            elif "current streak" in low:
                if i + 1 < len(texts) and is_num(texts[i + 1]):
                    c_val = texts[i + 1]
                    if i + 2 < len(texts):
                        c_rng = texts[i + 2]
                elif i + 2 < len(texts) and is_num(texts[i + 2]):
                    c_rng = texts[i + 1]
                    c_val = texts[i + 2]
            elif "longest streak" in low:
                if i > 0 and is_num(texts[i - 1]):
                    l_val = texts[i - 1]
                if i + 1 < len(texts):
                    l_rng = texts[i + 1]

        if t_val and c_val and l_val:
            return {
                "total": t_val,
                "total_range": t_rng or FALLBACK_STREAK["total_range"],
                "current": c_val,
                "current_range": c_rng or FALLBACK_STREAK["current_range"],
                "longest": l_val,
                "longest_range": l_rng or FALLBACK_STREAK["longest_range"],
            }
    except Exception as exc:
        print(f"[warn] streak fallback fetch failed: {exc}")
    return dict(FALLBACK_STREAK)


def fetch_stats(user: str) -> dict:
    profile, _ = fetch_github_json(f"https://api.github.com/users/{user}")
    repos, headers = fetch_github_json(f"https://api.github.com/users/{user}/repos?per_page=100&type=owner")
    assert isinstance(profile, dict) and isinstance(repos, list)

    public_repos = int(profile.get("public_repos", len(repos)))
    followers = int(profile.get("followers", 0))
    created_at = str(profile.get("created_at", "2023-01-01T00:00:00Z"))
    created_year = int(created_at[:4])
    stars = sum(int(r.get("stargazers_count", 0)) for r in repos)
    forks = sum(int(r.get("forks_count", 0)) for r in repos)

    owned_repos = [r for r in repos if not r.get("fork")]
    remaining = int(headers.get("x-ratelimit-remaining", "0") or "0")

    # Language bytes across non-fork owned repos (respect rate limit)
    lang_bytes: dict[str, int] = {}
    used_bytes = False
    if remaining >= len(owned_repos) + 5 or GITHUB_TOKEN:
        try:
            for r in owned_repos:
                l_url = r.get("languages_url")
                if not l_url:
                    continue
                ldata, lhdr = fetch_github_json(l_url)
                if isinstance(ldata, dict):
                    for lang, b in ldata.items():
                        lang_bytes[lang] = lang_bytes.get(lang, 0) + int(b)
                rem = int(lhdr.get("x-ratelimit-remaining", "10") or "10")
                if rem < 3:
                    break
            if lang_bytes:
                used_bytes = True
        except Exception as exc:
            print(f"[warn] language byte aggregation stopped early: {exc}")

    if not used_bytes:
        lang_bytes = {}
        for r in owned_repos:
            lang = r.get("language")
            if lang:
                lang_bytes[lang] = lang_bytes.get(lang, 0) + 1

    sorted_langs = sorted(lang_bytes.items(), key=lambda x: -x[1])
    total_lang = sum(v for _, v in sorted_langs) or 1
    top_6 = []
    for name, val in sorted_langs[:6]:
        top_6.append((name, (val / total_lang) * 100.0))
    other_pct = sum((val / total_lang) * 100.0 for _, val in sorted_langs[6:])

    streak = None
    try:
        streak = fetch_graphql_contributions(user, created_year)
    except Exception as exc:
        print(f"[warn] graphql contributions failed: {exc}")
    if not streak:
        streak = fetch_streak_fallback(user)

    return {
        "user": user,
        "public_repos": public_repos,
        "owned_repo_count": len(owned_repos),
        "followers": followers,
        "stars": stars,
        "forks": forks,
        "langs_mode": "bytes" if used_bytes else "repos",
        "top_langs": top_6,
        "other_pct": other_pct,
        "streak": streak,
    }


def render_pixel_sprite(grid, x0, y0, scale, palette):
    rects = []
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            color = palette.get(ch)
            if color:
                rects.append(
                    f'<rect x="{x0 + c * scale}" y="{y0 + r * scale}" '
                    f'width="{scale}" height="{scale}" fill="{color}"/>'
                )
    return "\n".join(rects)


def gui_frame_open(w: int, h: int, title: str, right_badge: str, badge_color: str, aria: str, clip_id: str) -> list[str]:
    rng = random.Random(505 if "Stats" in aria else 606)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{xml_escape(aria)}">',
        "<defs>",
        f'<clipPath id="{clip_id}"><rect x="18" y="40" width="{w - 36}" height="{h - 58}"/></clipPath>',
        "</defs>",
        '<g shape-rendering="crispEdges">',
        # Classic Minecraft outer beveled GUI frame
        f'<rect x="2" y="2" width="{w - 4}" height="{h - 4}" fill="#C6C6C6" stroke="#1E1E1E" stroke-width="4"/>',
        f'<rect x="4" y="4" width="{w - 8}" height="4" fill="#FFFFFF"/>',
        f'<rect x="4" y="4" width="4" height="{h - 8}" fill="#FFFFFF"/>',
        f'<rect x="4" y="{h - 8}" width="{w - 8}" height="4" fill="#555555"/>',
        f'<rect x="{w - 8}" y="4" width="4" height="{h - 8}" fill="#555555"/>',
        # Header title & right badge
        f'<text x="24" y="29" font-family="{MONO_FONT}" font-size="14" font-weight="bold" fill="#3A3A3A">{xml_escape(title)}</text>',
        f'<text x="{w - 24}" y="28" text-anchor="end" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="{badge_color}">{xml_escape(right_badge)}</text>',
        # Dark deepslate cavern interior
        f'<rect x="16" y="38" width="{w - 32}" height="{h - 54}" fill="#12161E" stroke="#373737" stroke-width="3"/>',
        f'<g clip-path="url(#{clip_id})">',
    ]
    for tx in range(18, w - 18, 32):
        for ty in range(40, h - 18, 32):
            tone = rng.choice(["#151A24", "#181D28", "#121720", "#141B22"])
            parts.append(f'<rect x="{tx}" y="{ty}" width="30" height="30" fill="{tone}"/>')
    parts.append("</g>")
    return parts


def build_stats_svg(stats: dict) -> str:
    w, h = 860, 250
    streak = stats["streak"]
    parts = gui_frame_open(
        w,
        h,
        f"Statistics — Player Scoreboard ({stats['user']})",
        "[LIVE STATS]",
        "#1E6B1E",
        f"Minecraft-themed GitHub Stats and Streak for {stats['user']}",
        "statsCanvasClip",
    )

    # Left Sub-panel (x=28..424) — Player Stats
    parts.append('<rect x="28" y="50" width="396" height="172" fill="#0B0E14" opacity="0.72" stroke="#2D3545" stroke-width="2"/>')
    parts.append('<rect x="28" y="50" width="396" height="2" fill="#3D9E3A"/>')

    # Pixel Diamond Sword icon
    sword = [
        "000012",
        "000123",
        "001230",
        "141300",
        "014000",
        "401000",
    ]
    parts.append(render_pixel_sprite(sword, 42, 60, 3, {"1": "#115C63", "2": "#4AEDD9", "3": "#A8FFFF", "4": "#8C6239"}))
    parts.append(f'<text x="68" y="75" font-family="{MONO_FONT}" font-size="13" font-weight="bold" fill="#55FFFF">PLAYER STATS</text>')
    parts.append('<rect x="42" y="83" width="368" height="2" fill="#232B3A"/>')

    # 4 Stat rows
    star_icon = ["00100", "01210", "12321", "01210", "01010"]
    chest_icon = ["11111", "12221", "13431", "12221", "11111"]
    emerald_icon = ["00100", "01210", "12321", "01210", "00100"]
    pick_icon = ["01110", "12321", "00400", "00400", "00400"]

    rows = [
        (star_icon, {"1": "#996600", "2": "#FFD700", "3": "#FFF8B0"}, "Total Stars Earned", str(stats["stars"]), "#FFD95A"),
        (chest_icon, {"1": "#4E341D", "2": "#B8945F", "3": "#1E1E1E", "4": "#D9D9D9"}, "Public Repositories", str(stats["public_repos"]), "#55FF55"),
        (emerald_icon, {"1": "#0A612B", "2": "#17DD62", "3": "#A3FFBF"}, "GitHub Followers", str(stats["followers"]), "#4AEDD9"),
        (pick_icon, {"1": "#555555", "2": "#BDBDBD", "3": "#FFFFFF", "4": "#8C6239"}, "Total Repo Forks", str(stats["forks"]), "#E6EDF3"),
    ]
    for idx, (icon, pal, label, val, vcol) in enumerate(rows):
        ry = 94 + idx * 24
        parts.append(render_pixel_sprite(icon, 44, ry, 3, pal))
        parts.append(
            f'<text x="68" y="{ry + 12}" font-family="{MONO_FONT}" font-size="12" font-weight="bold" fill="#D0D7DE">{xml_escape(label)}</text>'
        )
        # Dotted pixel leader
        for dx in range(224, 344, 10):
            parts.append(f'<rect x="{dx}" y="{ry + 8}" width="3" height="2" fill="#323C4E"/>')
        parts.append(
            f'<text x="406" y="{ry + 12}" text-anchor="end" font-family="{MONO_FONT}" font-size="13" font-weight="bold" fill="{vcol}">{xml_escape(val)}</text>'
        )

    # Bottom Rank XP Bar inside Left Panel
    tier = "NETHERITE TIER" if stats["stars"] >= 50 else ("DIAMOND TIER" if int(re.sub(r"[^0-9]", "", streak["total"]) or "0") >= 500 else "EMERALD TIER")
    parts.append(f'<text x="44" y="198" font-family="{MONO_FONT}" font-size="10" font-weight="bold" fill="#80FF20">RANK: {tier}</text>')
    parts.append(f'<text x="406" y="198" text-anchor="end" font-family="{MONO_FONT}" font-size="10" font-weight="bold" fill="#4AEDD9">XP READY</text>')
    parts.append('<rect x="44" y="203" width="362" height="10" fill="#1E251F" stroke="#000000" stroke-width="1"/>')
    parts.append(
        '<rect x="45" y="204" width="286" height="8" fill="#55FF55">'
        '<animate attributeName="opacity" values="0.82;1;0.82" dur="2.2s" repeatCount="indefinite"/>'
        "</rect>"
    )
    for sx in range(81, 404, 36):
        parts.append(f'<rect x="{sx}" y="204" width="2" height="8" fill="#131F14" opacity="0.7"/>')

    # Right Sub-panel (x=438..832) — Mining Streak
    parts.append('<rect x="438" y="50" width="394" height="172" fill="#0B0E14" opacity="0.72" stroke="#2D3545" stroke-width="2"/>')
    parts.append('<rect x="438" y="50" width="394" height="2" fill="#FFAA00"/>')

    flame = [
        "00100",
        "01210",
        "12321",
        "13431",
        "01210",
    ]
    flame_pal = {"1": "#C93B00", "2": "#FF7700", "3": "#FFCC00", "4": "#FFF7A8"}
    parts.append(render_pixel_sprite(flame, 452, 60, 3, flame_pal))
    parts.append(f'<text x="476" y="75" font-family="{MONO_FONT}" font-size="13" font-weight="bold" fill="#FFAA00">MINING STREAK</text>')
    parts.append('<rect x="452" y="83" width="366" height="2" fill="#232B3A"/>')

    # Vertical dividers separating 3 streak columns
    parts.append('<rect x="571" y="96" width="2" height="110" fill="#232B3A"/>')
    parts.append('<rect x="699" y="96" width="2" height="110" fill="#232B3A"/>')

    # Left Col: Total Contributions (cx=506)
    parts.append(
        f'<text x="506" y="136" text-anchor="middle" font-family="{MONO_FONT}" font-size="24" font-weight="bold" fill="#4AEDD9">{xml_escape(streak["total"])}</text>'
    )
    parts.append(
        f'<text x="506" y="162" text-anchor="middle" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="#FFFFFF">Total Mining</text>'
    )
    parts.append(
        f'<text x="506" y="182" text-anchor="middle" font-family="{MONO_FONT}" font-size="8.5" font-weight="bold" fill="#8B949E">{xml_escape(streak["total_range"])}</text>'
    )

    # Center Col: Current Streak Ring + Flickering Flame (cx=635, cy=130)
    parts.append("</g>")  # smooth circle ring
    parts.append(
        '<circle cx="635" cy="130" r="32" fill="#101812" stroke="#2D3B2F" stroke-width="6"/>'
        '<circle cx="635" cy="130" r="32" fill="none" stroke="#55FF55" stroke-width="5" '
        'stroke-dasharray="165 40" stroke-linecap="butt" transform="rotate(-118 635 130)">'
        '<animate attributeName="stroke" values="#55FF55;#80FF80;#4AEDD9;#55FF55" dur="3s" repeatCount="indefinite"/>'
        "</circle>"
    )
    parts.append('<g shape-rendering="crispEdges">')
    # Flickering pixel flame perched cleanly at top of ring
    parts.append(
        '<g>'
        '<animate attributeName="opacity" values="1;0.78;1;0.86;1" dur="0.9s" repeatCount="indefinite"/>'
        f"{render_pixel_sprite(flame, 625, 86, 4, flame_pal)}"
        "</g>"
    )
    parts.append(
        f'<text x="635" y="139" text-anchor="middle" font-family="{MONO_FONT}" font-size="25" font-weight="bold" fill="#FFFFFF">{xml_escape(streak["current"])}</text>'
    )
    parts.append(
        f'<text x="635" y="182" text-anchor="middle" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="#55FF55">Current Streak</text>'
    )
    parts.append(
        f'<text x="635" y="198" text-anchor="middle" font-family="{MONO_FONT}" font-size="9" font-weight="bold" fill="#A8B3C2">{xml_escape(streak["current_range"])}</text>'
    )

    # Right Col: Longest Streak (cx=766)
    parts.append(
        f'<text x="766" y="136" text-anchor="middle" font-family="{MONO_FONT}" font-size="24" font-weight="bold" fill="#FFFF55">{xml_escape(streak["longest"])}</text>'
    )
    parts.append(
        f'<text x="766" y="162" text-anchor="middle" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="#FFFFFF">Longest Streak</text>'
    )
    parts.append(
        f'<text x="766" y="182" text-anchor="middle" font-family="{MONO_FONT}" font-size="9" font-weight="bold" fill="#8B949E">{xml_escape(streak["longest_range"])}</text>'
    )

    parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts)


def build_languages_svg(stats: dict) -> str:
    w, h = 860, 225
    top_langs = list(stats["top_langs"])
    other_pct = float(stats["other_pct"])
    metric_label = (
        f"MINED ACROSS {stats['owned_repo_count']} REPOS"
        if stats["langs_mode"] == "bytes"
        else f"BY {stats['owned_repo_count']} OWNED REPOS"
    )
    parts = gui_frame_open(
        w,
        h,
        "Ore Veins — Top Languages",
        metric_label,
        "#3A3A3A",
        f"Minecraft-themed Top Languages Ore Veins for {stats['user']}",
        "langCanvasClip",
    )

    # Segmented Pixel Ore Bar (x=34..826, w=792, y=56..78)
    bx, by, bw, bh = 34, 56, 792, 22
    parts.append(f'<rect x="{bx - 2}" y="{by - 2}" width="{bw + 4}" height="{bh + 4}" fill="#080A0F" stroke="#3A4252" stroke-width="2"/>')

    segments = list(top_langs)
    if other_pct >= 0.4:
        segments.append(("Other", other_pct))
    seg_total = sum(p for _, p in segments) or 1.0
    cur_x = bx
    for i, (lang, pct) in enumerate(segments):
        col, hi = LANG_COLORS.get(lang, LANG_COLORS["Other"])
        seg_w = (bw - (cur_x - bx)) if i == len(segments) - 1 else max(4, round((pct / seg_total) * bw))
        if cur_x + seg_w > bx + bw:
            seg_w = bx + bw - cur_x
        if seg_w <= 0:
            continue
        parts.append(f'<rect x="{cur_x}" y="{by}" width="{seg_w}" height="{bh}" fill="{col}"/>')
        parts.append(f'<rect x="{cur_x}" y="{by}" width="{seg_w}" height="4" fill="{hi}"/>')
        parts.append(f'<rect x="{cur_x}" y="{by + bh - 3}" width="{seg_w}" height="3" fill="#000000" opacity="0.28"/>')
        if i < len(segments) - 1:
            parts.append(f'<rect x="{cur_x + seg_w - 1}" y="{by}" width="2" height="{bh}" fill="#0B0E14"/>')
        cur_x += seg_w

    # 2-Column x 3-Row Ore Block Legend
    ore_grid = [
        "111111",
        "123121",
        "112111",
        "131231",
        "121121",
        "111111",
    ]
    max_pct = max((p for _, p in top_langs), default=1.0) or 1.0
    for idx, (lang, pct) in enumerate(top_langs[:6]):
        col_i = idx % 2
        row_i = idx // 2
        cx = 34 if col_i == 0 else 446
        cy = 98 + row_i * 36
        main_col, hi_col = LANG_COLORS.get(lang, LANG_COLORS["Other"])

        # Card slot background
        parts.append(f'<rect x="{cx}" y="{cy}" width="380" height="28" fill="#0B0E14" opacity="0.72" stroke="#232B3A" stroke-width="1"/>')
        # Ore Block sprite (6x6 at scale 3 = 18x18)
        parts.append(
            render_pixel_sprite(ore_grid, cx + 6, cy + 5, 3, {"1": "#585E6B", "2": main_col, "3": hi_col})
        )
        # Language Name & Percentage
        parts.append(
            f'<text x="{cx + 32}" y="{cy + 14}" font-family="{MONO_FONT}" font-size="12" font-weight="bold" fill="#FFFFFF">{xml_escape(lang)}</text>'
        )
        parts.append(
            f'<text x="{cx + 370}" y="{cy + 14}" text-anchor="end" font-family="{MONO_FONT}" font-size="12" font-weight="bold" fill="{hi_col}">{pct:.1f}%</text>'
        )
        # Mini pixel progress bar under name
        bar_x, bar_y, bar_w = cx + 32, cy + 19, 338
        fill_w = max(4, int((pct / max_pct) * bar_w))
        parts.append(f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="5" fill="#181F2C"/>')
        parts.append(f'<rect x="{bar_x}" y="{bar_y}" width="{fill_w}" height="5" fill="{main_col}"/>')
        parts.append(f'<rect x="{bar_x}" y="{bar_y}" width="{fill_w}" height="2" fill="{hi_col}" opacity="0.8"/>')

    parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts)


def fetch_contribution_grid(user: str) -> list[list[tuple[str, int]]]:
    """Return ~53 Sunday-anchored week columns of (iso_date, level 0..4) tuples."""
    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    if GITHUB_TOKEN:
        try:
            today = dt.date.today()
            frm = (today - dt.timedelta(days=365)).isoformat() + "T00:00:00Z"
            to = today.isoformat() + "T23:59:59Z"
            query = (
                "query($login:String!,$from:DateTime!,$to:DateTime!){"
                "user(login:$login){contributionsCollection(from:$from,to:$to){"
                "contributionCalendar{weeks{contributionDays{date contributionLevel}}}}}}"
            )
            payload = json.dumps(
                {"query": query, "variables": {"login": user, "from": frm, "to": to}}
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.github.com/graphql",
                data=payload,
                headers={
                    "Authorization": f"Bearer {GITHUB_TOKEN}",
                    "User-Agent": "minecraft-readme-stats",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            weeks_raw = (
                data.get("data", {})
                .get("user", {})
                .get("contributionsCollection", {})
                .get("contributionCalendar", {})
                .get("weeks", [])
            )
            if weeks_raw:
                grid: list[list[tuple[str, int]]] = []
                for w in weeks_raw[-53:]:
                    col = [
                        (d["date"], level_map.get(d.get("contributionLevel", "NONE"), 0))
                        for d in w.get("contributionDays", [])
                    ]
                    if col:
                        grid.append(col)
                if len(grid) >= 50:
                    return grid
        except Exception as exc:
            print(f"[warn] graphql calendar fetch failed: {exc}")

    # Fallback: public GitHub contributions HTML endpoint
    raw, _ = http_get(
        f"https://github.com/users/{user}/contributions",
        accept="text/html,application/xhtml+xml,*/*",
    )
    html = raw.decode("utf-8", errors="replace")
    pairs = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html)
    if not pairs:
        raise RuntimeError(f"No contribution cells found for {user}")
    pairs_sorted = sorted(set((d, int(lvl)) for d, lvl in pairs), key=lambda x: x[0])

    # Group into Sunday-anchored week columns
    first_date = dt.date.fromisoformat(pairs_sorted[0][0])
    # Python weekday(): Mon=0..Sun=6; days since Sunday: (weekday + 1) % 7
    sun_offset = (first_date.weekday() + 1) % 7
    week_buckets: dict[int, dict[int, tuple[str, int]]] = {}
    for iso_d, lvl in pairs_sorted:
        d_obj = dt.date.fromisoformat(iso_d)
        delta_days = (d_obj - first_date).days + sun_offset
        w_idx = delta_days // 7
        dow = delta_days % 7  # 0=Sun..6=Sat
        week_buckets.setdefault(w_idx, {})[dow] = (iso_d, min(4, max(0, lvl)))

    grid = []
    for w_idx in sorted(week_buckets.keys())[-53:]:
        col = [week_buckets[w_idx][dow] for dow in sorted(week_buckets[w_idx].keys())]
        grid.append(col)
    return grid


def build_mining_game_svg(grid: list[list[tuple[str, int]]], user: str) -> str:
    w, h = 860, 248
    num_cols = len(grid)
    cell, gap = 13, 2
    pitch = cell + gap
    grid_w = num_cols * pitch - gap
    x0 = (w - grid_w) // 2
    y0 = 68

    parts = gui_frame_open(
        w,
        h,
        "Daily Mining Activity — Overworld Contribution Mine",
        "[STEVE vs MOBS]",
        "#1E6B1E",
        f"Animated Minecraft contribution mining game for {user}",
        "mineCanvasClip",
    )

    # Dark mined-tunnel backdrop behind grid
    parts.append(
        f'<rect x="{x0 - 4}" y="{y0 - 4}" width="{grid_w + 8}" height="{7 * pitch - gap + 8}" '
        f'fill="#090C11" stroke="#262E3D" stroke-width="2"/>'
    )

    # Subtle wooden mineshaft rail accents along rows 1, 3, 5
    for r_idx in (1, 3, 5):
        ry = y0 + r_idx * pitch + cell // 2
        parts.append(
            f'<rect x="{x0}" y="{ry - 1}" width="{grid_w}" height="2" fill="#4A3423" opacity="0.45"/>'
        )

    # Day-of-week labels (M, W, F)
    for dow, lbl in ((1, "M"), (3, "W"), (5, "F")):
        ly = y0 + dow * pitch + 10
        parts.append(
            f'<text x="{x0 - 11}" y="{ly}" text-anchor="middle" font-family="{MONO_FONT}" '
            f'font-size="9" font-weight="bold" fill="#8B949E">{lbl}</text>'
        )

    # Month labels aligned to month-start columns (skip close overlaps < 3 cols)
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    last_month = None
    last_lbl_col = -10
    for c_idx, col_days in enumerate(grid):
        if not col_days:
            continue
        m = int(col_days[0][0][5:7])
        if m != last_month and c_idx - last_lbl_col >= 3:
            mx = x0 + c_idx * pitch
            parts.append(
                f'<text x="{mx}" y="58" font-family="{MONO_FONT}" font-size="10" '
                f'font-weight="bold" fill="#A8B3C2">{month_names[m - 1]}</text>'
            )
            last_lbl_col = c_idx
        last_month = m

    # Serpentine timing math (30s synchronized loop)
    dur = 30.0
    run_frac = 0.88
    reset_frac = 0.98
    total_dist = 6 * num_cols + (num_cols - 1) if num_cols > 0 else 1

    # Ore block color specs: (base, speck1, speck2)
    ore_styles = {
        0: ("#1B212C", "#252D3B", None),
        1: ("#255B35", "#42B55A", None),
        2: ("#1E8C3F", "#55FF55", "#9CFF9C"),
        3: ("#187C8C", "#4AEDD9", "#A8FFFF"),
        4: ("#9E7208", "#FFD700", "#A8FFFF"),
    }

    active_days = 0
    for c_idx, col_days in enumerate(grid):
        for iso_d, lvl in col_days:
            r_idx = (dt.date.fromisoformat(iso_d).weekday() + 1) % 7
            bx = x0 + c_idx * pitch
            by = y0 + r_idx * pitch
            base, sp1, sp2 = ore_styles[lvl]

            if lvl == 0:
                parts.append(f'<rect x="{bx}" y="{by}" width="{cell}" height="{cell}" fill="{base}"/>')
                parts.append(f'<rect x="{bx}" y="{by}" width="{cell}" height="2" fill="{sp1}"/>')
            else:
                active_days += 1
                step_in_row = c_idx if r_idx % 2 == 0 else (num_cols - 1 - c_idx)
                dist = r_idx * num_cols + step_in_row
                t_hit = (dist / total_dist) * run_frac
                t_hit = min(0.975, max(0.002, t_hit))
                kt = f"0;{t_hit:.4f};{reset_frac:.4f};1"
                parts.append(
                    f'<g opacity="1">'
                    f'<animate attributeName="opacity" dur="{dur:.0f}s" repeatCount="indefinite" '
                    f'calcMode="discrete" keyTimes="{kt}" values="1;0.14;1;1"/>'
                    f'<rect x="{bx}" y="{by}" width="{cell}" height="{cell}" fill="{base}"/>'
                    f'<rect x="{bx + 2}" y="{by + 3}" width="3" height="3" fill="{sp1}"/>'
                    f'<rect x="{bx + 8}" y="{by + 7}" width="3" height="3" fill="{sp2 or sp1}"/>'
                    f"</g>"
                )

    # Exact Euclidean serpentine polyline vertices (center of each row start/end)
    verts: list[tuple[float, float]] = []
    for r_idx in range(7):
        cy = y0 + r_idx * pitch + cell / 2.0
        lx = x0 + cell / 2.0
        rx = x0 + (num_cols - 1) * pitch + cell / 2.0
        if r_idx % 2 == 0:
            verts.append((lx, cy))
            verts.append((rx, cy))
        else:
            verts.append((rx, cy))
            verts.append((lx, cy))

    cum_len = [0.0]
    for i in range(1, len(verts)):
        dx = verts[i][0] - verts[i - 1][0]
        dy = verts[i][1] - verts[i - 1][1]
        cum_len.append(cum_len[-1] + math.hypot(dx, dy))
    total_len = cum_len[-1] or 1.0

    path_d = "M " + " L ".join(f"{vx:.1f},{vy:.1f}" for vx, vy in verts)
    base_kps = [d / total_len for d in cum_len]

    # Steve keyTimes & keyPoints (0 -> run_frac moving smoothly, hold until reset, snap back)
    steve_kts = ["0.0000"]
    steve_kps = ["0.0000"]
    for i in range(1, len(verts)):
        steve_kts.append(f"{base_kps[i] * run_frac:.4f}")
        steve_kps.append(f"{base_kps[i]:.4f}")
    steve_kts.extend([f"{reset_frac:.4f}", "1.0000"])
    steve_kps.extend(["1.0000", "0.0000"])

    # Creeper chasing behind Steve along same path (delayed by 0.045)
    delay = 0.045
    creeper_kts = ["0.0000", f"{delay:.4f}"]
    creeper_kps = ["0.0000", "0.0000"]
    for i in range(1, len(verts)):
        kt = delay + base_kps[i] * run_frac
        if kt < reset_frac:
            creeper_kts.append(f"{kt:.4f}")
            creeper_kps.append(f"{base_kps[i]:.4f}")
    creeper_kts.extend([f"{reset_frac:.4f}", "1.0000"])
    creeper_kps.extend([creeper_kps[-1], "0.0000"])

    # Close crispEdges briefly for smooth animateMotion while sprites themselves keep crisp pixels
    parts.append("</g>")

    # 1. Patrolling Enderman along row 2
    ey = y0 + 2 * pitch + cell / 2.0
    enderman_path = f"M {x0 + 40:.1f},{ey:.1f} L {x0 + grid_w - 40:.1f},{ey:.1f} L {x0 + 40:.1f},{ey:.1f}"
    parts.append(
        '<g shape-rendering="crispEdges">'
        f'<animateMotion dur="14s" repeatCount="indefinite" path="{enderman_path}"/>'
        '<rect x="-6" y="-8" width="12" height="16" fill="#181822" stroke="#000000" stroke-width="1"/>'
        '<rect x="-5" y="-4" width="3" height="2" fill="#E040FB"/>'
        '<rect x="2" y="-4" width="3" height="2" fill="#E040FB"/>'
        '<rect x="-3" y="4" width="6" height="4" fill="#0B0B12"/>'
        "</g>"
    )

    # 2. Patrolling Zombie along row 5
    zy = y0 + 5 * pitch + cell / 2.0
    zombie_path = f"M {x0 + grid_w - 50:.1f},{zy:.1f} L {x0 + 50:.1f},{zy:.1f} L {x0 + grid_w - 50:.1f},{zy:.1f}"
    parts.append(
        '<g shape-rendering="crispEdges">'
        f'<animateMotion dur="18s" repeatCount="indefinite" path="{zombie_path}"/>'
        '<rect x="-6" y="-7" width="12" height="8" fill="#4F8A42" stroke="#1E3B18" stroke-width="1"/>'
        '<rect x="-4" y="-4" width="2" height="2" fill="#101A0E"/>'
        '<rect x="2" y="-4" width="2" height="2" fill="#101A0E"/>'
        '<rect x="-5" y="1" width="10" height="6" fill="#1E7C88"/>'
        "</g>"
    )

    # 3. Chasing Creeper behind Steve (fades in cleanly once Steve pulls ahead)
    parts.append(
        '<g shape-rendering="crispEdges" opacity="0">'
        f'<animate attributeName="opacity" dur="{dur:.0f}s" repeatCount="indefinite" '
        f'calcMode="discrete" keyTimes="0.0000;{delay:.4f};{reset_frac:.4f};1.0000" values="0;1;0;0"/>'
        f'<animateMotion dur="{dur:.0f}s" repeatCount="indefinite" calcMode="linear" '
        f'keyTimes="{";".join(creeper_kts)}" keyPoints="{";".join(creeper_kps)}" path="{path_d}"/>'
        '<rect x="-6" y="-6" width="12" height="12" fill="#4BAE3E" stroke="#163812" stroke-width="1"/>'
        '<rect x="-4" y="-4" width="3" height="3" fill="#111A10"/>'
        '<rect x="1" y="-4" width="3" height="3" fill="#111A10"/>'
        '<rect x="-2" y="-1" width="4" height="3" fill="#111A10"/>'
        '<rect x="-4" y="1" width="2" height="3" fill="#111A10"/>'
        '<rect x="2" y="1" width="2" height="3" fill="#111A10"/>'
        "</g>"
    )

    # 4. Hero Sprite: Pixel Steve with swinging Diamond Pickaxe
    parts.append(
        '<g shape-rendering="crispEdges">'
        f'<animateMotion dur="{dur:.0f}s" repeatCount="indefinite" calcMode="linear" '
        f'keyTimes="{";".join(steve_kts)}" keyPoints="{";".join(steve_kps)}" path="{path_d}"/>'
        # Soft glow ring around Steve so he pops sharply against the ore grid
        '<circle cx="0" cy="0" r="10" fill="#4AEDD9" opacity="0.22"/>'
        # Hair & head
        '<rect x="-6" y="-7" width="12" height="9" fill="#C69C6D" stroke="#2B1B0E" stroke-width="1"/>'
        '<rect x="-6" y="-7" width="12" height="3" fill="#4E3018"/>'
        '<rect x="-4" y="-3" width="2" height="2" fill="#2A2A8C"/>'
        '<rect x="2" y="-3" width="2" height="2" fill="#2A2A8C"/>'
        # Cyan shirt
        '<rect x="-5" y="2" width="10" height="5" fill="#1E9AAA"/>'
        # Swinging Diamond Pickaxe
        '<g transform="translate(5, 1)">'
        '<animateTransform attributeName="transform" type="rotate" values="-28;26;-28" dur="0.38s" repeatCount="indefinite" additive="sum"/>'
        '<rect x="0" y="-6" width="2" height="10" fill="#8C6239"/>'
        '<rect x="-3" y="-8" width="8" height="2" fill="#4AEDD9"/>'
        '<rect x="-4" y="-6" width="2" height="2" fill="#1CB0BF"/>'
        '<rect x="4" y="-6" width="2" height="2" fill="#A8FFFF"/>'
        "</g>"
        "</g>"
    )

    parts.append('<g shape-rendering="crispEdges">')

    # Bottom HUD Legend Bar (y=186..220)
    parts.append('<rect x="34" y="186" width="792" height="30" fill="#0B0E14" opacity="0.82" stroke="#232B3A" stroke-width="1"/>')
    parts.append(
        f'<text x="50" y="205" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="#A8B3C2">Less</text>'
    )
    for lvl_i in range(5):
        sx = 88 + lvl_i * 19
        sy = 195
        base, sp1, sp2 = ore_styles[lvl_i]
        parts.append(f'<rect x="{sx}" y="{sy}" width="13" height="13" fill="{base}" stroke="#000000" stroke-width="1"/>')
        parts.append(f'<rect x="{sx + 2}" y="{sy + 3}" width="3" height="3" fill="{sp1}"/>')
        if sp2:
            parts.append(f'<rect x="{sx + 8}" y="{sy + 7}" width="3" height="3" fill="{sp2}"/>')
    parts.append(
        f'<text x="190" y="205" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="#A8B3C2">More</text>'
    )

    # Pixel Diamond Pickaxe HUD icon on right
    pick_mini = [
        "01110",
        "12321",
        "00400",
        "00400",
        "00400",
    ]
    parts.append(render_pixel_sprite(pick_mini, 536, 193, 3, {"1": "#115C63", "2": "#4AEDD9", "3": "#A8FFFF", "4": "#8C6239"}))
    parts.append(
        f'<text x="810" y="205" text-anchor="end" font-family="{MONO_FONT}" font-size="11" font-weight="bold" fill="#D0D7DE">'
        f'ORE VEINS: <tspan fill="#55FF55">{active_days}</tspan> ACTIVE DAYS  |  <tspan fill="#4AEDD9">{num_cols}</tspan> WEEKS'
        f"</text>"
    )

    parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = fetch_stats(GITHUB_USER)
    print(
        f"Fetched stats for {stats['user']}: repos={stats['public_repos']} stars={stats['stars']} "
        f"forks={stats['forks']} followers={stats['followers']} langs_mode={stats['langs_mode']} "
        f"streak={stats['streak']}"
    )
    print("Top languages:", [(n, round(p, 1)) for n, p in stats["top_langs"]])

    stats_path = OUT_DIR / "minecraft-stats.svg"
    langs_path = OUT_DIR / "minecraft-languages.svg"
    mine_path = OUT_DIR / "minecraft-mining-game.svg"
    stats_svg = build_stats_svg(stats)
    langs_svg = build_languages_svg(stats)
    stats_path.write_text(stats_svg, encoding="utf-8")
    langs_path.write_text(langs_svg, encoding="utf-8")
    print(f"Wrote {stats_path} ({len(stats_svg):,} bytes)")
    print(f"Wrote {langs_path} ({len(langs_svg):,} bytes)")

    grid = fetch_contribution_grid(GITHUB_USER)
    mine_svg = build_mining_game_svg(grid, GITHUB_USER)
    mine_path.write_text(mine_svg, encoding="utf-8")
    print(f"Wrote {mine_path} ({len(mine_svg):,} bytes, weeks={len(grid)})")


if __name__ == "__main__":
    main()
