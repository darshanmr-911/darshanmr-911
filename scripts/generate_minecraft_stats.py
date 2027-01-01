#!/usr/bin/env python3
"""Fetch live GitHub stats & generate Minecraft-themed SVG scoreboards."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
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

def xml_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _format_reset_ts(reset_header: str | None) -> str:
    if not reset_header or not reset_header.isdigit():
        return "unknown"
    try:
        return dt.datetime.fromtimestamp(int(reset_header), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (ValueError, OSError):
        return reset_header


def http_request(
    url: str,
    *,
    token: str = "",
    accept: str = "application/vnd.github+json",
    method: str = "GET",
    body: bytes | None = None,
    max_retries: int = 3,
) -> tuple[bytes, dict[str, str]]:
    headers = {"User-Agent": "minecraft-readme-stats", "Accept": accept}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"

    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return resp.read(), resp_headers
        except urllib.error.HTTPError as exc:
            err_headers = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
            remaining = err_headers.get("x-ratelimit-remaining")
            reset_at = _format_reset_ts(err_headers.get("x-ratelimit-reset"))
            retry_after = err_headers.get("retry-after")

            if exc.code == 401:
                raise RuntimeError(
                    f"GitHub authentication failed (HTTP 401) for {url}. "
                    "Verify GITHUB_TOKEN or STATS_TOKEN is valid and not expired."
                ) from exc

            if exc.code in (403, 429):
                if remaining == "0":
                    raise RuntimeError(
                        f"GitHub API rate limit exhausted (HTTP {exc.code}) for {url}; resets at {reset_at}."
                    ) from exc
                wait_s = int(retry_after) if (retry_after and retry_after.isdigit()) else 2 ** attempt
                if attempt < max_retries and wait_s <= 60:
                    print(
                        f"[warn] HTTP {exc.code} (possible secondary rate limit) for {url}; "
                        f"retrying in {wait_s}s ({attempt}/{max_retries})...",
                        file=sys.stderr,
                    )
                    time.sleep(wait_s)
                    last_exc = exc
                    continue
                raise RuntimeError(
                    f"GitHub API forbidden/rate-limited (HTTP {exc.code}) for {url} "
                    f"(remaining={remaining}, reset={reset_at})."
                ) from exc

            if 500 <= exc.code < 600 and attempt < max_retries:
                wait_s = 2 ** attempt
                print(
                    f"[warn] Transient HTTP {exc.code} for {url}; retrying in {wait_s}s ({attempt}/{max_retries})...",
                    file=sys.stderr,
                )
                time.sleep(wait_s)
                last_exc = exc
                continue
            raise RuntimeError(f"HTTP {exc.code} error fetching {url}: {exc.reason}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last_exc = exc
            if attempt < max_retries:
                wait_s = 2 ** attempt
                print(
                    f"[warn] Network error fetching {url} ({exc}); retrying in {wait_s}s ({attempt}/{max_retries})...",
                    file=sys.stderr,
                )
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"Network error fetching {url} after {max_retries} attempts: {exc}") from exc

    raise RuntimeError(f"Failed fetching {url}: {last_exc}")


def http_get(url: str, accept: str = "application/vnd.github+json", token: str = "") -> tuple[bytes, dict]:
    eff_token = token if token else GITHUB_TOKEN
    return http_request(url, token=eff_token, accept=accept)


def fetch_github_json(url: str, token: str = "") -> tuple[object, dict]:
    raw, headers = http_get(url, token=token)
    return json.loads(raw.decode("utf-8")), headers


def fetch_all_owned_repos(user: str, token: str) -> tuple[list[dict], dict[str, str]]:
    all_repos: list[dict] = []
    last_headers: dict[str, str] = {}
    page = 1
    while True:
        url = f"https://api.github.com/users/{user}/repos?per_page=100&type=owner&page={page}"
        batch, headers = fetch_github_json(url, token=token)
        if not isinstance(batch, list):
            raise RuntimeError(f"Unexpected repos payload type for page {page}: {type(batch).__name__}")
        last_headers = headers
        all_repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
        if page > 20:
            break
    return all_repos, last_headers


def _compute_streak_summary(days: list[tuple[dt.date, int]], total_all: int, today: dt.date) -> dict[str, str]:
    if not days:
        raise RuntimeError("No contribution days available to compute streak metrics")
    days_sorted = sorted(dict(days).items(), key=lambda x: x[0])

    def fmt_short(d: dt.date) -> str:
        return d.strftime("%b %-d")

    def fmt_long(d: dt.date) -> str:
        return d.strftime("%b %-d, %Y")

    active_dates = [d for d, c in days_sorted if c > 0]
    first_active = active_dates[0] if active_dates else days_sorted[0][0]

    best_len = 0
    best_start = best_end = None
    run_len = 0
    run_start = None
    prev_d = None
    for d, c in days_sorted:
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

    day_map = dict(days_sorted)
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


def fetch_graphql_contributions(user: str, created_year: int, token: str) -> dict[str, str]:
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required for GraphQL contribution queries")
    today = dt.date.today()
    days: list[tuple[dt.date, int]] = []
    total_all = 0
    query = (
        "query($login:String!,$from:DateTime!,$to:DateTime!){"
        "user(login:$login){contributionsCollection(from:$from,to:$to){"
        "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"
    )
    for year in range(created_year, today.year + 1):
        frm = f"{year}-01-01T00:00:00Z"
        to = f"{year}-12-31T23:59:59Z"
        payload = json.dumps(
            {"query": query, "variables": {"login": user, "from": frm, "to": to}}
        ).encode("utf-8")
        raw, hdrs = http_request(
            "https://api.github.com/graphql",
            token=token,
            accept="application/json",
            method="POST",
            body=payload,
        )
        rem = hdrs.get("x-ratelimit-remaining")
        if rem is not None and rem.isdigit() and int(rem) < 5:
            print(f"[warn] GraphQL rate limit low (remaining={rem})", file=sys.stderr)
        data = json.loads(raw.decode("utf-8"))
        if data.get("errors"):
            raise RuntimeError(f"GitHub GraphQL errors for {year}: {data['errors']}")
        user_obj = (data.get("data") or {}).get("user")
        if not user_obj:
            raise RuntimeError(f"GitHub user '{user}' not found in GraphQL response for {year}")
        cal = user_obj["contributionsCollection"]["contributionCalendar"]
        total_all += int(cal["totalContributions"])
        for week in cal["weeks"]:
            for d in week["contributionDays"]:
                date_obj = dt.date.fromisoformat(d["date"])
                if date_obj <= today:
                    days.append((date_obj, int(d["contributionCount"])))

    return _compute_streak_summary(days, total_all, today)


def fetch_public_html_contributions(user: str, created_year: int) -> dict[str, str]:
    """Live public GitHub contributions parser for unauthenticated local runs (never hardcoded)."""
    today = dt.date.today()
    days_map: dict[dt.date, int] = {}
    for year in range(created_year, today.year + 1):
        url = f"https://github.com/users/{user}/contributions?from={year}-01-01&to={year}-12-31"
        raw, _ = http_request(url, accept="text/html")
        html = raw.decode("utf-8", errors="replace")
        id_to_date: dict[str, str] = {}
        for m in re.finditer(r"<td\b([^>]+)>", html):
            attrs = m.group(1)
            dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', attrs)
            im = re.search(r'id="(contribution-day-component-[^"]+)"', attrs)
            if dm and im:
                id_to_date[im.group(1)] = dm.group(1)
        if not id_to_date:
            raise RuntimeError(f"No contribution calendar cells found in public HTML for {year}")
        for cid, tip in re.findall(
            r'<tool-tip[^>]*for="(contribution-day-component-[^"]+)"[^>]*>([^<]+)</tool-tip>',
            html,
        ):
            iso = id_to_date.get(cid)
            if not iso:
                continue
            d_obj = dt.date.fromisoformat(iso)
            if d_obj > today:
                continue
            cm = re.search(r"([\d,]+)\s+contribution", tip)
            days_map[d_obj] = int(cm.group(1).replace(",", "")) if cm else 0
    if not days_map:
        raise RuntimeError(f"No live contribution data parsed from public GitHub HTML for {user}")
    days = sorted(days_map.items(), key=lambda x: x[0])
    total_all = sum(c for _, c in days)
    return _compute_streak_summary(days, total_all, today)


def fetch_stats(user: str, token: str = "", require_token: bool = False) -> dict:
    if require_token and not token:
        raise RuntimeError("GITHUB_TOKEN is required (--require-token) but is missing.")

    profile, _ = fetch_github_json(f"https://api.github.com/users/{user}", token=token)
    repos, headers = fetch_all_owned_repos(user, token=token)
    if not isinstance(profile, dict):
        raise RuntimeError("Unexpected GitHub user profile payload")

    public_repos = int(profile.get("public_repos", len(repos)))
    followers = int(profile.get("followers", 0))
    created_at = str(profile.get("created_at", ""))
    if not re.match(r"^\d{4}-", created_at):
        raise RuntimeError(f"Missing or invalid created_at for '{user}': {created_at!r}")
    created_year = int(created_at[:4])
    stars = sum(int(r.get("stargazers_count", 0)) for r in repos)
    forks = sum(int(r.get("forks_count", 0)) for r in repos)

    owned_repos = [r for r in repos if not r.get("fork")]
    remaining = int(headers.get("x-ratelimit-remaining", "0") or "0")

    # Language bytes across non-fork owned repos (respect rate limit)
    lang_bytes: dict[str, int] = {}
    used_bytes = False
    if remaining >= len(owned_repos) + 5 or token:
        for r in owned_repos:
            l_url = r.get("languages_url")
            if not l_url:
                continue
            ldata, lhdr = fetch_github_json(l_url, token=token)
            if isinstance(ldata, dict):
                for lang, b in ldata.items():
                    lang_bytes[lang] = lang_bytes.get(lang, 0) + int(b)
            rem = int(lhdr.get("x-ratelimit-remaining", "10") or "10")
            if rem < 3 and not token:
                print("[warn] Stopping unauthenticated language byte fetch near rate limit", file=sys.stderr)
                break
        if lang_bytes:
            used_bytes = True

    if not used_bytes:
        if require_token:
            raise RuntimeError("Failed to retrieve repository language byte counts from GitHub API.")
        lang_bytes = {}
        for r in owned_repos:
            lang = r.get("language")
            if lang:
                lang_bytes[lang] = lang_bytes.get(lang, 0) + 1
        if not lang_bytes:
            raise RuntimeError("No repository language data available from GitHub API.")

    sorted_langs = sorted(lang_bytes.items(), key=lambda x: -x[1])
    total_lang = sum(v for _, v in sorted_langs) or 1
    top_6 = [(name, (val / total_lang) * 100.0) for name, val in sorted_langs[:6]]
    other_pct = sum((val / total_lang) * 100.0 for _, val in sorted_langs[6:])

    if token:
        streak = fetch_graphql_contributions(user, created_year, token)
    else:
        streak = fetch_public_html_contributions(user, created_year)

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
    """Clean full-width Minecraft arcade maze game matching classic contribution graph layout."""
    from collections import deque

    num_cols = len(grid)
    num_rows = 7
    cell, gap = 20, 2
    pitch = cell + gap
    x0, y0 = 0, 18
    w = num_cols * pitch
    h = 184

    # Map active contribution cells
    level_grid: dict[tuple[int, int], int] = {}
    for c_idx, col_days in enumerate(grid):
        for iso_d, lvl in col_days:
            r_idx = (dt.date.fromisoformat(iso_d).weekday() + 1) % 7
            level_grid[(c_idx, r_idx)] = lvl

    tile_colors = {
        0: "#161b22",
        1: "#1b4728",
        2: "#26733b",
        3: "#39b854",
        4: "#66ff7a",
    }

    # --- Build clean, airy, 100%-connected arcade maze walls ---
    def edge_key(a: tuple[int, int], b: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int]]:
        return (a, b) if a <= b else (b, a)

    walls: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    def is_fully_connected(test_walls: set) -> bool:
        seen = {(0, 0)}
        q = deque([(0, 0)])
        while q:
            c, r = q.popleft()
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nc, nr = c + dc, r + dr
                if 0 <= nc < num_cols and 0 <= nr < num_rows and (nc, nr) not in seen:
                    if edge_key((c, r), (nc, nr)) not in test_walls:
                        seen.add((nc, nr))
                        q.append((nc, nr))
        return len(seen) == num_cols * num_rows

    def try_add_wall(a: tuple[int, int], b: tuple[int, int]) -> None:
        if not (0 <= a[0] < num_cols and 0 <= a[1] < num_rows):
            return
        if not (0 <= b[0] < num_cols and 0 <= b[1] < num_rows):
            return
        ek = edge_key(a, b)
        if ek in walls:
            return
        walls.add(ek)
        if not is_fully_connected(walls):
            walls.remove(ek)

    # Classic Pac-Man-inspired corridor & chamber motifs repeated cleanly across board
    rng = random.Random(42)
    for block_start in range(0, num_cols, 7):
        span = min(4, num_cols - block_start)
        row_top = rng.choice([0, 1])
        row_bot = rng.choice([4, 5])
        for c in range(block_start, block_start + span):
            if c % 7 != 3:
                try_add_wall((c, row_top), (c, row_top + 1))
        for c in range(block_start + 1, min(num_cols, block_start + span + 2)):
            if (c + block_start) % 5 != 0:
                try_add_wall((c, row_bot), (c, row_bot + 1))

    for c_base in range(3, num_cols - 3, 6):
        v_start = rng.choice([1, 2])
        v_len = rng.choice([2, 3])
        for r in range(v_start, min(num_rows - 1, v_start + v_len)):
            try_add_wall((c_base, r), (c_base + 1, r))
        cap_r = v_start + 1 if v_start + 1 < num_rows - 1 else v_start
        for c in range(c_base + 1, min(num_cols - 1, c_base + 4)):
            try_add_wall((c, cap_r), (c, cap_r + 1))

    for c in range(0, num_cols - 1, 9):
        for dc in range(3):
            if c + dc < num_cols:
                try_add_wall((c + dc, 2), (c + dc, 3))

    def cell_center(cell_pos: tuple[int, int]) -> tuple[int, int]:
        return (x0 + cell_pos[0] * pitch + cell // 2, y0 + cell_pos[1] * pitch + cell // 2)

    def neighbors(pos: tuple[int, int]) -> list[tuple[int, int]]:
        c, r = pos
        out = []
        for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nc, nr = c + dc, r + dr
            if 0 <= nc < num_cols and 0 <= nr < num_rows and edge_key(pos, (nc, nr)) not in walls:
                out.append((nc, nr))
        return out

    def bfs_path(start: tuple[int, int], targets: set[tuple[int, int]]) -> list[tuple[int, int]]:
        if start in targets:
            return [start]
        prev: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        q = deque([start])
        while q:
            cur = q.popleft()
            for nb in neighbors(cur):
                if nb in prev:
                    continue
                prev[nb] = cur
                if nb in targets:
                    path = [nb]
                    while prev[path[-1]] is not None:
                        path.append(prev[path[-1]])
                    path.reverse()
                    return path
                q.append(nb)
        return [start]

    # --- Steve's BFS Mining Path (mines 100% of active cells, zero wall clipping) ---
    unmined = {pos for pos, lvl in level_grid.items() if lvl > 0}
    start_pos = min(unmined, key=lambda p: (p[0], p[1])) if unmined else (0, 0)
    steve_path: list[tuple[int, int]] = [start_pos]
    first_visit: dict[tuple[int, int], int] = {}
    if start_pos in unmined:
        first_visit[start_pos] = 0
        unmined.remove(start_pos)

    cur = start_pos
    while unmined:
        seg = bfs_path(cur, unmined)
        for nxt in seg[1:]:
            steve_path.append(nxt)
            step_idx = len(steve_path) - 1
            if nxt in unmined:
                first_visit[nxt] = step_idx
                unmined.remove(nxt)
        cur = steve_path[-1]

    def compress_path_d(pts: list[tuple[int, int]]) -> str:
        """Merge collinear orthogonal segments into compact SVG M/L path."""
        coords = [cell_center(p) for p in pts]
        if len(coords) <= 1:
            x, y = coords[0]
            return f"M{x},{y}"
        kept = [coords[0]]
        for i in range(1, len(coords) - 1):
            dx1 = coords[i][0] - coords[i - 1][0]
            dy1 = coords[i][1] - coords[i - 1][1]
            dx2 = coords[i + 1][0] - coords[i][0]
            dy2 = coords[i + 1][1] - coords[i][1]
            if dx1 * dy2 != dy1 * dx2:
                kept.append(coords[i])
        kept.append(coords[-1])
        return "M" + " L".join(f"{x},{y}" for x, y in kept)

    def build_mob_loop(anchor: tuple[int, int], target_steps: int, seed_val: int) -> list[tuple[int, int]]:
        """Build a smooth closed wall-respecting corridor loop around anchor."""
        mrng = random.Random(seed_val)
        ac = max(0, min(num_cols - 1, anchor[0]))
        ar = max(0, min(num_rows - 1, anchor[1]))
        start = (ac, ar)
        path = [start]
        prev = None
        cur_p = start
        visited_cnt = {start: 1}
        for _ in range(target_steps):
            nbs = neighbors(cur_p)
            if not nbs:
                break
            non_back = [n for n in nbs if n != prev] or nbs
            min_v = min(visited_cnt.get(n, 0) for n in non_back)
            choices = [n for n in non_back if visited_cnt.get(n, 0) == min_v]
            nxt = mrng.choice(choices)
            path.append(nxt)
            visited_cnt[nxt] = visited_cnt.get(nxt, 0) + 1
            prev = cur_p
            cur_p = nxt
        back = bfs_path(cur_p, {start})
        path.extend(back[1:])
        return path

    total_steps = max(1, len(steve_path) - 1)
    dur = max(45, min(75, round(total_steps * 0.13)))
    run_frac = 0.93
    reset_frac = 0.98
    steve_d = compress_path_d(steve_path)

    # --- Build crisp SVG ---
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img" '
        f'aria-label="Minecraft arcade maze contribution game for {xml_escape(user)}">',
        f'<rect width="{w}" height="{h}" fill="#0d1117"/>',
    ]

    # Month labels matching GitHub clean typography
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    last_month = None
    last_lbl_col = -10
    for c_idx, col_days in enumerate(grid):
        if not col_days:
            continue
        m = int(col_days[0][0][5:7])
        if m != last_month and c_idx - last_lbl_col >= 3:
            mx = x0 + c_idx * pitch + 2
            parts.append(
                f'<text x="{mx}" y="12" font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif" '
                f'font-size="10" fill="#8b949e">{month_names[m - 1]}</text>'
            )
            last_lbl_col = c_idx
        last_month = m

    # Contribution tiles (clean big 20x20 blocks, zero internal clutter)
    for c_idx in range(num_cols):
        for r_idx in range(num_rows):
            lvl = level_grid.get((c_idx, r_idx))
            if lvl is None:
                continue
            bx = x0 + c_idx * pitch
            by = y0 + r_idx * pitch
            orig_col = tile_colors[lvl]
            if lvl == 0:
                parts.append(f'<rect x="{bx}" y="{by}" width="{cell}" height="{cell}" rx="3" fill="{orig_col}"/>')
            else:
                visit_step = first_visit.get((c_idx, r_idx), 0)
                t_hit = min(0.975, max(0.001, (visit_step / total_steps) * run_frac))
                kt = f"0;{t_hit:.4f};{reset_frac:.4f};1"
                vals = f"{orig_col};#161b22;{orig_col};{orig_col}"
                parts.append(
                    f'<rect x="{bx}" y="{by}" width="{cell}" height="{cell}" rx="3" fill="{orig_col}">'
                    f'<animate attributeName="fill" dur="{dur}s" repeatCount="indefinite" '
                    f'calcMode="discrete" keyTimes="{kt}" values="{vals}"/>'
                    f"</rect>"
                )

    # Crisp white-silver arcade maze walls right inside the 2px gaps
    wall_lines = []
    for (c1, r1), (c2, r2) in sorted(walls):
        if r1 == r2:
            wx = x0 + (max(c1, c2)) * pitch - 1
            wy1 = y0 + r1 * pitch - 1
            wy2 = wy1 + pitch
            wall_lines.append(f"M{wx},{wy1} L{wx},{wy2}")
        else:
            wy = y0 + (max(r1, r2)) * pitch - 1
            wx1 = x0 + c1 * pitch - 1
            wx2 = wx1 + pitch
            wall_lines.append(f"M{wx1},{wy} L{wx2},{wy}")
    if wall_lines:
        parts.append(
            f'<path d="{" ".join(wall_lines)}" fill="none" stroke="#e6edf3" stroke-width="2.2" stroke-linecap="square"/>'
        )

    # --- 4 High-Contrast 20x20 Minecraft Mobs on Closed BFS Maze Loops ---
    mob_specs = [
        (
            int(num_cols * 0.36),
            1,
            34,
            19,
            801,
            # Pink Axolotl (vivid Pinky contrast)
            '<rect x="-7" y="-5" width="14" height="10" rx="2" fill="#FF7EB6" stroke="#8C1D53" stroke-width="1"/>'
            '<rect x="-10" y="-4" width="3" height="2" fill="#E03A8C"/>'
            '<rect x="-10" y="0" width="3" height="2" fill="#E03A8C"/>'
            '<rect x="7" y="-4" width="3" height="2" fill="#E03A8C"/>'
            '<rect x="7" y="0" width="3" height="2" fill="#E03A8C"/>'
            '<rect x="-4" y="-2" width="2" height="3" fill="#1F0A14"/>'
            '<rect x="2" y="-2" width="2" height="3" fill="#1F0A14"/>'
            '<rect x="-2" y="2" width="4" height="1.5" fill="#B52B6B"/>',
        ),
        (
            int(num_cols * 0.53),
            3,
            38,
            22,
            802,
            # Blaze (vivid Orange-Gold Clyde contrast)
            '<rect x="-6" y="-6" width="12" height="10" fill="#FF9900" stroke="#7A3800" stroke-width="1"/>'
            '<rect x="-4" y="-3" width="3" height="2" fill="#FFFF66"/>'
            '<rect x="1" y="-3" width="3" height="2" fill="#FFFF66"/>'
            '<rect x="-8" y="2" width="2" height="6" fill="#FFD95A"/>'
            '<rect x="-3" y="4" width="2" height="5" fill="#FFAA00"/>'
            '<rect x="1" y="4" width="2" height="5" fill="#FFAA00"/>'
            '<rect x="6" y="2" width="2" height="6" fill="#FFD95A"/>',
        ),
        (
            int(num_cols * 0.72),
            5,
            36,
            20,
            803,
            # Charged Creeper (vivid Cyan Inky contrast)
            '<rect x="-7" y="-7" width="14" height="14" fill="#4AEDD9" stroke="#0C4A52" stroke-width="1"/>'
            '<rect x="-8" y="-8" width="16" height="16" fill="none" stroke="#A8FFFF" stroke-width="1" opacity="0.85"/>'
            '<rect x="-5" y="-4" width="3" height="3" fill="#0B191C"/>'
            '<rect x="2" y="-4" width="3" height="3" fill="#0B191C"/>'
            '<rect x="-2" y="-1" width="4" height="3" fill="#0B191C"/>'
            '<rect x="-4" y="1" width="2" height="4" fill="#0B191C"/>'
            '<rect x="2" y="1" width="2" height="4" fill="#0B191C"/>',
        ),
        (
            int(num_cols * 0.90),
            1,
            32,
            18,
            804,
            # Magma Cube (vivid Red Blinky contrast)
            '<rect x="-7" y="-7" width="14" height="14" fill="#FF3B3B" stroke="#5C0B0B" stroke-width="1"/>'
            '<rect x="-7" y="-1" width="14" height="2" fill="#7A1111"/>'
            '<rect x="-5" y="-4" width="3" height="2" fill="#FFE066"/>'
            '<rect x="2" y="-4" width="3" height="2" fill="#FFE066"/>'
            '<rect x="-5" y="2" width="10" height="2" fill="#FF9900"/>'
            '<rect x="-3" y="4" width="2" height="2" fill="#FFE066"/>'
            '<rect x="1" y="4" width="2" height="2" fill="#FFE066"/>',
        ),
    ]

    for ac, ar, t_steps, m_dur, m_seed, sprite in mob_specs:
        loop_pts = build_mob_loop((ac, ar), t_steps, m_seed)
        mob_d = compress_path_d(loop_pts)
        parts.append(
            '<g shape-rendering="crispEdges">'
            f'<animateMotion dur="{m_dur}s" repeatCount="indefinite" path="{mob_d}"/>'
            f"{sprite}"
            "</g>"
        )

    # --- Hero: Pixel Steve with Swinging Gold Pickaxe ---
    parts.append(
        '<g shape-rendering="crispEdges">'
        f'<animateMotion dur="{dur}s" repeatCount="indefinite" calcMode="linear" '
        f'keyPoints="0;1;1;0" keyTimes="0;{run_frac:.4f};{reset_frac:.4f};1" path="{steve_d}"/>'
        '<circle cx="0" cy="0" r="11" fill="#FFD95A" opacity="0.22"/>'
        # Brown hair & warm face
        '<rect x="-7" y="-8" width="14" height="11" fill="#F2C094" stroke="#3D2614" stroke-width="1"/>'
        '<rect x="-7" y="-8" width="14" height="4" fill="#5C3A21"/>'
        '<rect x="-4" y="-3" width="2" height="2" fill="#1F2937"/>'
        '<rect x="2" y="-3" width="2" height="2" fill="#1F2937"/>'
        '<rect x="-2" y="0" width="4" height="1.5" fill="#9E6240"/>'
        # Bright cyan tunic
        '<rect x="-6" y="3" width="12" height="6" fill="#00C4D4" stroke="#0B4F57" stroke-width="0.8"/>'
        # Swinging Gold Pickaxe
        '<g transform="translate(6, 1)">'
        '<animateTransform attributeName="transform" type="rotate" values="-28;26;-28" dur="0.34s" repeatCount="indefinite" additive="sum"/>'
        '<rect x="0" y="-7" width="2" height="12" fill="#8C6239"/>'
        '<rect x="-4" y="-9" width="10" height="3" fill="#FFD700"/>'
        '<rect x="-5" y="-7" width="2" height="2" fill="#FFAA00"/>'
        '<rect x="5" y="-7" width="2" height="2" fill="#FFF7A8"/>'
        "</g>"
        "</g>"
    )

    parts.append("</svg>")
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Minecraft-themed GitHub stats & top languages SVGs.")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USER", GITHUB_USER))
    parser.add_argument("--output-dir", type=Path, default=OUT_DIR)
    parser.add_argument(
        "--require-token",
        action="store_true",
        help="Require GITHUB_TOKEN and strictly use GitHub GraphQL API (fail loudly on errors).",
    )
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    try:
        stats = fetch_stats(args.username, token=token, require_token=args.require_token)
    except Exception as exc:
        print(f"[error] Failed to fetch live GitHub stats for '{args.username}': {exc}", file=sys.stderr)
        print("[info] No SVG files were overwritten.", file=sys.stderr)
        return 1

    stats_svg = build_stats_svg(stats)
    langs_svg = build_languages_svg(stats)
    ET.fromstring(stats_svg)
    ET.fromstring(langs_svg)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stats_path = args.output_dir / "minecraft-stats.svg"
    langs_path = args.output_dir / "minecraft-languages.svg"
    stats_path.write_text(stats_svg, encoding="utf-8")
    langs_path.write_text(langs_svg, encoding="utf-8")

    print(
        f"Fetched stats for {stats['user']}: repos={stats['public_repos']} stars={stats['stars']} "
        f"forks={stats['forks']} followers={stats['followers']} langs_mode={stats['langs_mode']} "
        f"streak={stats['streak']}"
    )
    print("Top languages:", [(n, round(p, 1)) for n, p in stats["top_langs"]])
    print(f"Wrote {stats_path} ({len(stats_svg):,} bytes)")
    print(f"Wrote {langs_path} ({len(langs_svg):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
