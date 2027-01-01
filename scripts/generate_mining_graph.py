#!/usr/bin/env python3
"""Generate a dynamic, animated, Minecraft-inspired 365-day contribution mining world SVG.

Data sources:
  1. GitHub GraphQL API (primary, requires GITHUB_TOKEN).
  2. Public GitHub contributions HTML endpoint (fallback for local runs without a token).

Private contributions note:
  GitHub's default Actions GITHUB_TOKEN only includes public contributions. To include
  private contributions, enable "Include private contributions on my profile" in GitHub
  Settings -> Profile, or provide a personal access token (read:user) via an optional
  repository secret named STATS_TOKEN.

Safety guarantees:
  - Never generates fake contribution data.
  - Preserves the existing output SVG if data fetching fails or returns empty data.
  - Validates generated SVG XML strictly before writing to disk.
  - Uses Python standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_USER = "darshanmr-911"
DEFAULT_OUT = ROOT_DIR / "assets" / "minecraft-mining-game.svg"
MONO = "'Courier New', 'Lucida Console', monospace"

# Exact palette specification
PALETTE = {
    "stone": "#737373",
    "coal": "#252525",
    "iron": "#D8B5A0",
    "gold": "#FFD700",
    "redstone": "#FF3333",
    "diamond": "#55FFFF",
    "emerald": "#00FF7F",
    "xp": "#80FF00",
    "lava": "#FF6600",
    "bedrock": "#252525",
    "bg": "#10141C",
}

ORE_ORDER = ("coal", "iron", "gold", "redstone", "diamond", "emerald")
ORE_META = {
    "stone": {"label": "Stone", "range": "0", "color": "#9CA3AF"},
    "coal": {"label": "Coal", "range": "1–3", "color": "#A3A3A3"},
    "iron": {"label": "Iron", "range": "4–6", "color": "#D8B5A0"},
    "gold": {"label": "Gold", "range": "7–10", "color": "#FFD700"},
    "redstone": {"label": "Redstone", "range": "11–15", "color": "#FF3333"},
    "diamond": {"label": "Diamond", "range": "16–20", "color": "#55FFFF"},
    "emerald": {"label": "Emerald", "range": "21+", "color": "#00FF7F"},
}


def xml_esc(value: Any) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def classify_ore(count: int) -> str:
    """Map a single day's contribution count to its exact ore block type."""
    if count <= 0:
        return "stone"
    if count <= 3:
        return "coal"
    if count <= 6:
        return "iron"
    if count <= 10:
        return "gold"
    if count <= 15:
        return "redstone"
    if count <= 20:
        return "diamond"
    return "emerald"


def compute_metrics(days: list[tuple[dt.date, int]]) -> dict[str, Any]:
    """Compute real contribution stats, ore counts, custom XP/levels, and 11 achievements."""
    if not days:
        raise ValueError("Cannot compute metrics from an empty day list")

    days_sorted = sorted(days, key=lambda item: item[0])
    start_date = days_sorted[0][0]
    end_date = days_sorted[-1][0]

    total_contributions = sum(max(0, c) for _, c in days_sorted)
    active_days = sum(1 for _, c in days_sorted if c > 0)

    ore_counts = {k: 0 for k in ("stone", "coal", "iron", "gold", "redstone", "diamond", "emerald")}
    highest_count = 0
    highest_date: dt.date | None = None
    for d, c in days_sorted:
        c_val = max(0, c)
        ore_counts[classify_ore(c_val)] += 1
        if c_val > highest_count:
            highest_count = c_val
            highest_date = d

    # Longest streak within the displayed period (strictly consecutive calendar days)
    longest_streak = 0
    longest_start: dt.date | None = None
    longest_end: dt.date | None = None
    run_len = 0
    run_start: dt.date | None = None
    prev_d: dt.date | None = None
    for d, c in days_sorted:
        if c > 0:
            if prev_d is not None and (d - prev_d).days == 1 and run_len > 0:
                run_len += 1
            else:
                run_len = 1
                run_start = d
            if run_len > longest_streak:
                longest_streak = run_len
                longest_start = run_start
                longest_end = d
        else:
            run_len = 0
            run_start = None
        prev_d = d

    # Current streak ending at end_date (grace rule: if end_date == 0 and previous day > 0, keep active)
    day_map = {d: max(0, c) for d, c in days_sorted}
    cursor = end_date
    if day_map.get(cursor, 0) == 0 and day_map.get(cursor - dt.timedelta(days=1), 0) > 0:
        cursor = cursor - dt.timedelta(days=1)
    current_end = cursor
    current_streak = 0
    while cursor in day_map and day_map[cursor] > 0:
        current_streak += 1
        cursor = cursor - dt.timedelta(days=1)
    current_start = cursor + dt.timedelta(days=1) if current_streak > 0 else None

    # Transparent custom XP gamification system: 1 contribution = 10 XP; 1,000 XP = 1 Level
    total_xp = total_contributions * 10
    level = total_xp // 1000
    xp_in_level = total_xp % 1000
    xp_to_next = 1000 - xp_in_level
    xp_progress = xp_in_level / 1000.0

    achievements = [
        {
            "id": "getting_started",
            "title": "Getting Started",
            "rule": "First contribution",
            "icon": "pick",
            "color": "#80FF00",
            "unlocked": total_contributions >= 1,
        },
        {
            "id": "coal_collector",
            "title": "Coal Collector",
            "rule": "First coal day",
            "icon": "coal",
            "color": "#B0B0B0",
            "unlocked": ore_counts["coal"] >= 1,
        },
        {
            "id": "iron_miner",
            "title": "Iron Miner",
            "rule": "First iron day",
            "icon": "iron",
            "color": "#D8B5A0",
            "unlocked": ore_counts["iron"] >= 1,
        },
        {
            "id": "gold_rush",
            "title": "Gold Rush",
            "rule": "First gold day",
            "icon": "gold",
            "color": "#FFD700",
            "unlocked": ore_counts["gold"] >= 1,
        },
        {
            "id": "redstone_engineer",
            "title": "Redstone Engineer",
            "rule": "First redstone day",
            "icon": "redstone",
            "color": "#FF3333",
            "unlocked": ore_counts["redstone"] >= 1,
        },
        {
            "id": "diamond_hunter",
            "title": "Diamond Hunter",
            "rule": "First diamond day",
            "icon": "diamond",
            "color": "#55FFFF",
            "unlocked": ore_counts["diamond"] >= 1,
        },
        {
            "id": "emerald_master",
            "title": "Emerald Master",
            "rule": "First emerald day",
            "icon": "emerald",
            "color": "#00FF7F",
            "unlocked": ore_counts["emerald"] >= 1,
        },
        {
            "id": "consistent_miner",
            "title": "Consistent Miner",
            "rule": "7-day streak",
            "icon": "flame",
            "color": "#FF9900",
            "unlocked": longest_streak >= 7,
        },
        {
            "id": "mining_expert",
            "title": "Mining Expert",
            "rule": "30-day streak",
            "icon": "helmet",
            "color": "#55FFFF",
            "unlocked": longest_streak >= 30,
        },
        {
            "id": "legendary_miner",
            "title": "Legendary Miner",
            "rule": "100-day streak",
            "icon": "crown",
            "color": "#FFD700",
            "unlocked": longest_streak >= 100,
        },
        {
            "id": "master_builder",
            "title": "Master Builder",
            "rule": "1,000 contribs",
            "icon": "trophy",
            "color": "#00FF7F",
            "unlocked": total_contributions >= 1000,
        },
    ]

    return {
        "start_date": start_date,
        "end_date": end_date,
        "total_days": len(days_sorted),
        "total_contributions": total_contributions,
        "active_days": active_days,
        "current_streak": current_streak,
        "current_range": (
            f"{current_start.strftime('%b %-d')} – {current_end.strftime('%b %-d')}"
            if current_start
            else "No active streak"
        ),
        "longest_streak": longest_streak,
        "longest_range": (
            f"{longest_start.strftime('%b %-d')} – {longest_end.strftime('%b %-d')}"
            if longest_start and longest_end
            else "—"
        ),
        "highest_count": highest_count,
        "highest_date": highest_date.strftime("%b %-d, %Y") if highest_date else "—",
        "ore_counts": ore_counts,
        "total_xp": total_xp,
        "level": level,
        "xp_in_level": xp_in_level,
        "xp_to_next": xp_to_next,
        "xp_progress": xp_progress,
        "achievements": achievements,
        "unlocked_count": sum(1 for a in achievements if a["unlocked"]),
    }


def group_calendar_weeks(days: list[tuple[dt.date, int]]) -> list[list[tuple[dt.date, int] | None]]:
    """Arrange chronological days into Sunday-anchored week columns (row 0 = Sun .. row 6 = Sat).

    Incomplete first and last weeks are padded with None so calendar alignment stays exact,
    including leap years (Feb 29).
    """
    if not days:
        return []
    days_sorted = sorted(days, key=lambda item: item[0])
    day_map = {d: c for d, c in days_sorted}
    first_d = days_sorted[0][0]
    last_d = days_sorted[-1][0]

    # Align start back to Sunday (Python weekday(): Mon=0..Sun=6)
    first_sun = first_d - dt.timedelta(days=(first_d.weekday() + 1) % 7)
    # Align end forward to Saturday
    days_to_sat = 6 - ((last_d.weekday() + 1) % 7)
    last_sat = last_d + dt.timedelta(days=days_to_sat)

    weeks: list[list[tuple[dt.date, int] | None]] = []
    cur = first_sun
    while cur <= last_sat:
        col: list[tuple[dt.date, int] | None] = []
        for _ in range(7):
            if cur in day_map:
                col.append((cur, day_map[cur]))
            else:
                col.append(None)
            cur += dt.timedelta(days=1)
        weeks.append(col)
    return weeks


def slice_last_365_days(raw_days: list[tuple[dt.date, int]], end_date: dt.date | None = None) -> list[tuple[dt.date, int]]:
    """Return exactly the last 365 calendar days ending at end_date (inclusive)."""
    if not raw_days:
        return []
    dedup = {d: max(0, int(c)) for d, c in raw_days}
    latest = end_date if end_date is not None else max(dedup.keys())
    start = latest - dt.timedelta(days=364)
    return [(start + dt.timedelta(days=i), dedup.get(start + dt.timedelta(days=i), 0)) for i in range(365)]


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
    accept: str = "application/json",
    method: str = "GET",
    body: bytes | None = None,
    max_retries: int = 3,
) -> tuple[bytes, dict[str, str]]:
    headers = {"User-Agent": "minecraft-mining-graph", "Accept": accept}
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


def fetch_contributions_graphql(username: str, token: str) -> list[tuple[dt.date, int]]:
    """Fetch last 365 days of exact daily contributions via GitHub GraphQL API."""
    today = dt.date.today()
    start = today - dt.timedelta(days=364)
    query = (
        "query($login:String!,$from:DateTime!,$to:DateTime!){"
        "user(login:$login){"
        "contributionsCollection(from:$from,to:$to){"
        "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount weekday}}}"
        "}}}"
    )
    payload = json.dumps(
        {
            "query": query,
            "variables": {
                "login": username,
                "from": f"{start.isoformat()}T00:00:00Z",
                "to": f"{today.isoformat()}T23:59:59Z",
            },
        }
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
        print(f"[warn] GitHub GraphQL rate limit nearly exhausted (remaining={rem})", file=sys.stderr)
    data = json.loads(raw.decode("utf-8"))

    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    user_obj = (data.get("data") or {}).get("user")
    if not user_obj:
        raise RuntimeError(f"GitHub user '{username}' not found in GraphQL response")

    weeks = user_obj["contributionsCollection"]["contributionCalendar"]["weeks"]
    days: list[tuple[dt.date, int]] = []
    for week in weeks:
        for d in week.get("contributionDays", []):
            days.append((dt.date.fromisoformat(d["date"]), int(d["contributionCount"])))
    if not days:
        raise RuntimeError("GitHub GraphQL returned zero contribution days")
    return slice_last_365_days(days, end_date=today)


def fetch_contributions_public_html(username: str) -> list[tuple[dt.date, int]]:
    """Fallback for unauthenticated local runs using GitHub's public contributions fragment."""
    raw, _ = http_request(
        f"https://github.com/users/{username}/contributions",
        accept="text/html",
    )
    html = raw.decode("utf-8", errors="replace")

    id_to_date: dict[str, str] = {}
    for m in re.finditer(r"<td\b([^>]+)>", html):
        attrs = m.group(1)
        dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', attrs)
        im = re.search(r'id="(contribution-day-component-[^"]+)"', attrs)
        if dm and im:
            id_to_date[im.group(1)] = dm.group(1)

    if not id_to_date:
        raise RuntimeError("Could not parse contribution day cells from public GitHub HTML")

    days: list[tuple[dt.date, int]] = []
    for cid, tip_text in re.findall(
        r'<tool-tip[^>]*for="(contribution-day-component-[^"]+)"[^>]*>([^<]+)</tool-tip>',
        html,
    ):
        iso = id_to_date.get(cid)
        if not iso:
            continue
        cm = re.search(r"([\d,]+)\s+contribution", tip_text)
        cnt = int(cm.group(1).replace(",", "")) if cm else 0
        days.append((dt.date.fromisoformat(iso), cnt))

    if not days:
        raise RuntimeError("Could not parse contribution counts from public GitHub tooltips")

    return slice_last_365_days(days)


def fetch_contributions(username: str, token: str, require_token: bool = False) -> tuple[list[tuple[dt.date, int]], str]:
    """Fetch 365-day contribution data with strict CI enforcement and graceful local fallback."""
    if require_token and not token:
        raise RuntimeError("GITHUB_TOKEN is required (--require-token) but is missing.")
    if token:
        return fetch_contributions_graphql(username, token), "graphql"
    return fetch_contributions_public_html(username), "public-html"


# ==============================================================================
# PIXEL ART REUSABLE DEFINITIONS
# ==============================================================================

def build_defs() -> str:
    """Build reusable SVG <defs> for ore blocks, icons, gradients, and clipPaths."""
    return """<defs>
  <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0%" stop-color="#0B1124"/>
    <stop offset="100%" stop-color="#192A4F"/>
  </linearGradient>
  <linearGradient id="cavernGrad" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0%" stop-color="#141923"/>
    <stop offset="100%" stop-color="#0D1017"/>
  </linearGradient>
  <linearGradient id="xpGrad" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0%" stop-color="#56CC00"/>
    <stop offset="55%" stop-color="#80FF00"/>
    <stop offset="100%" stop-color="#B8FF59"/>
  </linearGradient>
  <linearGradient id="xpSweep" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0"/>
    <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.45"/>
    <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
  </linearGradient>
  <linearGradient id="lavaGrad" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0%" stop-color="#FF9900"/>
    <stop offset="45%" stop-color="#FF6600"/>
    <stop offset="100%" stop-color="#C83200"/>
  </linearGradient>
  <radialGradient id="torchGlow" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#FFCC33" stop-opacity="0.55"/>
    <stop offset="60%" stop-color="#FF6600" stop-opacity="0.18"/>
    <stop offset="100%" stop-color="#FF6600" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="lanternGlow" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#FFE680" stop-opacity="0.50"/>
    <stop offset="100%" stop-color="#FF9900" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="chestGlow" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#FFD700" stop-opacity="0.80"/>
    <stop offset="100%" stop-color="#FFD700" stop-opacity="0"/>
  </radialGradient>
  <clipPath id="frameClip"><rect x="0" y="0" width="1120" height="710" rx="8"/></clipPath>
  <clipPath id="lavaClip"><rect x="0" y="652" width="1120" height="34"/></clipPath>
  <clipPath id="xpClip"><rect x="128" y="199" width="956" height="14" rx="2"/></clipPath>

  <!-- Reusable 16x16 textured pixel-art ore blocks (exact palette) -->
  <g id="blk-stone" shape-rendering="crispEdges">
    <rect width="16" height="16" fill="#737373"/>
    <rect x="0" y="0" width="16" height="2" fill="#8C8C8C"/>
    <rect x="0" y="0" width="2" height="16" fill="#858585"/>
    <rect x="0" y="14" width="16" height="2" fill="#525252"/>
    <rect x="14" y="0" width="2" height="16" fill="#525252"/>
    <rect x="3" y="4" width="4" height="2" fill="#636363"/>
    <rect x="9" y="9" width="4" height="2" fill="#636363"/>
    <rect x="5" y="10" width="3" height="2" fill="#808080"/>
    <rect x="10" y="3" width="2" height="2" fill="#5A5A5A"/>
  </g>
  <g id="blk-coal" shape-rendering="crispEdges">
    <use href="#blk-stone"/>
    <rect x="2" y="3" width="4" height="3" fill="#252525"/>
    <rect x="3" y="3" width="2" height="1" fill="#424242"/>
    <rect x="9" y="2" width="4" height="4" fill="#1C1C1C"/>
    <rect x="10" y="3" width="2" height="1" fill="#3D3D3D"/>
    <rect x="4" y="9" width="5" height="4" fill="#252525"/>
    <rect x="5" y="10" width="2" height="1" fill="#424242"/>
    <rect x="11" y="10" width="3" height="3" fill="#181818"/>
  </g>
  <g id="blk-iron" shape-rendering="crispEdges">
    <use href="#blk-stone"/>
    <rect x="2" y="3" width="5" height="3" fill="#A88470"/>
    <rect x="3" y="3" width="3" height="2" fill="#D8B5A0"/>
    <rect x="3" y="3" width="1" height="1" fill="#F2DCCB"/>
    <rect x="9" y="4" width="4" height="3" fill="#A88470"/>
    <rect x="10" y="4" width="2" height="2" fill="#D8B5A0"/>
    <rect x="4" y="9" width="4" height="4" fill="#A88470"/>
    <rect x="5" y="10" width="2" height="2" fill="#D8B5A0"/>
    <rect x="10" y="10" width="4" height="3" fill="#D8B5A0"/>
    <rect x="11" y="10" width="2" height="1" fill="#F2DCCB"/>
  </g>
  <g id="blk-gold" shape-rendering="crispEdges">
    <use href="#blk-stone"/>
    <rect x="2" y="3" width="4" height="3" fill="#B88600"/>
    <rect x="2" y="3" width="3" height="2" fill="#FFD700"/>
    <rect x="2" y="3" width="1" height="1" fill="#FFF7B0"/>
    <rect x="9" y="2" width="5" height="4" fill="#B88600"/>
    <rect x="10" y="3" width="3" height="2" fill="#FFD700"/>
    <rect x="10" y="3" width="1" height="1" fill="#FFF7B0"/>
    <rect x="4" y="9" width="4" height="4" fill="#B88600"/>
    <rect x="5" y="10" width="3" height="2" fill="#FFD700"/>
    <rect x="10" y="9" width="4" height="4" fill="#FFD700"/>
    <rect x="11" y="10" width="2" height="1" fill="#FFF7B0"/>
  </g>
  <g id="blk-redstone" shape-rendering="crispEdges">
    <use href="#blk-stone"/>
    <rect x="2" y="2" width="4" height="4" fill="#8C1010"/>
    <rect x="3" y="3" width="2" height="2" fill="#FF3333"/>
    <rect x="10" y="3" width="4" height="4" fill="#8C1010"/>
    <rect x="11" y="4" width="2" height="2" fill="#FF3333"/>
    <rect x="3" y="10" width="4" height="4" fill="#8C1010"/>
    <rect x="4" y="11" width="2" height="2" fill="#FF3333"/>
    <rect x="9" y="10" width="4" height="3" fill="#FF3333"/>
    <rect x="10" y="10" width="1" height="1" fill="#FFA3A3"/>
  </g>
  <g id="blk-diamond" shape-rendering="crispEdges">
    <use href="#blk-stone"/>
    <rect x="2" y="3" width="4" height="4" fill="#117E8C"/>
    <rect x="3" y="3" width="3" height="3" fill="#55FFFF"/>
    <rect x="3" y="3" width="1" height="1" fill="#FFFFFF"/>
    <rect x="9" y="2" width="4" height="4" fill="#117E8C"/>
    <rect x="10" y="3" width="2" height="2" fill="#55FFFF"/>
    <rect x="10" y="3" width="1" height="1" fill="#E6FFFF"/>
    <rect x="4" y="9" width="5" height="4" fill="#117E8C"/>
    <rect x="5" y="10" width="3" height="2" fill="#55FFFF"/>
    <rect x="5" y="10" width="1" height="1" fill="#FFFFFF"/>
    <rect x="11" y="10" width="3" height="3" fill="#55FFFF"/>
  </g>
  <g id="blk-emerald" shape-rendering="crispEdges">
    <use href="#blk-stone"/>
    <rect x="3" y="2" width="4" height="5" fill="#067D42"/>
    <rect x="4" y="3" width="2" height="3" fill="#00FF7F"/>
    <rect x="4" y="3" width="1" height="1" fill="#D4FFE8"/>
    <rect x="10" y="3" width="3" height="4" fill="#067D42"/>
    <rect x="10" y="4" width="2" height="2" fill="#00FF7F"/>
    <rect x="3" y="10" width="4" height="4" fill="#067D42"/>
    <rect x="4" y="11" width="2" height="2" fill="#00FF7F"/>
    <rect x="9" y="9" width="5" height="5" fill="#067D42"/>
    <rect x="10" y="10" width="3" height="3" fill="#00FF7F"/>
    <rect x="10" y="10" width="1" height="1" fill="#FFFFFF"/>
  </g>

  <!-- Subtle pulsing / sparkle overlays for high-tier ores (keeps blocks always legible) -->
  <g id="ov-redstone" shape-rendering="crispEdges">
    <rect x="3" y="3" width="2" height="2" fill="#FF9999"/>
    <rect x="11" y="4" width="2" height="2" fill="#FF9999"/>
    <rect x="4" y="11" width="2" height="2" fill="#FF9999"/>
  </g>
  <g id="ov-diamond" shape-rendering="crispEdges">
    <rect x="1" y="1" width="2" height="2" fill="#FFFFFF"/>
    <rect x="13" y="13" width="2" height="2" fill="#C4FFFF"/>
  </g>
  <g id="ov-emerald" shape-rendering="crispEdges">
    <rect x="0" y="0" width="16" height="16" fill="none" stroke="#00FF7F" stroke-width="1"/>
  </g>

  <!-- Achievement / HUD 14x14 icons -->
  <g id="ico-pick" shape-rendering="crispEdges">
    <rect x="3" y="1" width="8" height="2" fill="#55FFFF"/>
    <rect x="1" y="3" width="2" height="2" fill="#1DB3C0"/>
    <rect x="11" y="3" width="2" height="2" fill="#E6FFFF"/>
    <rect x="6" y="3" width="2" height="10" fill="#8C5F38"/>
  </g>
  <g id="ico-flame" shape-rendering="crispEdges">
    <rect x="6" y="1" width="2" height="3" fill="#FF6600"/>
    <rect x="4" y="4" width="6" height="4" fill="#FF6600"/>
    <rect x="3" y="7" width="8" height="5" fill="#FF3333"/>
    <rect x="5" y="6" width="4" height="5" fill="#FFD700"/>
    <rect x="6" y="8" width="2" height="3" fill="#FFF7B0"/>
  </g>
  <g id="ico-helmet" shape-rendering="crispEdges">
    <rect x="3" y="3" width="8" height="6" fill="#55FFFF"/>
    <rect x="2" y="8" width="10" height="2" fill="#1DB3C0"/>
    <rect x="5" y="4" width="4" height="3" fill="#FFD700"/>
    <rect x="6" y="5" width="2" height="1" fill="#FFFFFF"/>
  </g>
  <g id="ico-crown" shape-rendering="crispEdges">
    <rect x="2" y="4" width="2" height="6" fill="#FFD700"/>
    <rect x="6" y="2" width="2" height="8" fill="#FFD700"/>
    <rect x="10" y="4" width="2" height="6" fill="#FFD700"/>
    <rect x="2" y="8" width="10" height="4" fill="#C89B00"/>
    <rect x="6" y="9" width="2" height="2" fill="#55FFFF"/>
  </g>
  <g id="ico-trophy" shape-rendering="crispEdges">
    <rect x="3" y="2" width="8" height="6" fill="#00FF7F"/>
    <rect x="1" y="3" width="2" height="3" fill="#0A9E52"/>
    <rect x="11" y="3" width="2" height="3" fill="#0A9E52"/>
    <rect x="6" y="8" width="2" height="3" fill="#0A9E52"/>
    <rect x="4" y="11" width="6" height="2" fill="#FFD700"/>
  </g>
  <g id="ico-locked" shape-rendering="crispEdges">
    <rect x="4" y="2" width="6" height="4" fill="none" stroke="#6B7280" stroke-width="2"/>
    <rect x="3" y="6" width="8" height="6" fill="#4B5563" stroke="#6B7280" stroke-width="1"/>
    <rect x="6" y="8" width="2" height="2" fill="#1F2937"/>
  </g>
</defs>"""


def build_surface_layer(username: str) -> str:
    rng = random.Random(11)
    parts = [
        '<rect x="0" y="0" width="1120" height="58" fill="url(#skyGrad)"/>',
        '<g shape-rendering="crispEdges">',
    ]
    # Twinkling stars
    for _ in range(38):
        sx = rng.randint(14, 1106)
        sy = rng.randint(6, 36)
        sz = rng.choice([2, 2, 3])
        col = rng.choice(["#FFFFFF", "#CFE4FF", "#FFF6C2"])
        dur = f"{rng.uniform(2.0, 4.4):.2f}s"
        beg = f"{rng.uniform(0, 2.8):.2f}s"
        parts.append(
            f'<rect x="{sx}" y="{sy}" width="{sz}" height="{sz}" fill="{col}" opacity="0.85">'
            f'<animate attributeName="opacity" values="1;0.2;1" dur="{dur}" begin="{beg}" repeatCount="indefinite"/>'
            "</rect>"
        )
    # Blocky moon (right side)
    parts.append(
        '<rect x="1032" y="10" width="28" height="28" fill="#FFFDF0"/>'
        '<rect x="1032" y="10" width="28" height="4" fill="#FFFFFF"/>'
        '<rect x="1038" y="18" width="6" height="6" fill="#DDD9C4"/>'
        '<rect x="1048" y="26" width="6" height="6" fill="#CFCBB4"/>'
    )
    # Surface grass + dirt cross-section (y=46..78)
    for bx in range(0, 1120, 20):
        # Dirt body
        dcol = rng.choice(["#866043", "#7D583C", "#745036"])
        parts.append(f'<rect x="{bx}" y="54" width="20" height="24" fill="{dcol}"/>')
        parts.append(f'<rect x="{bx + rng.randint(2, 12)}" y="{rng.randint(58, 70)}" width="4" height="4" fill="#5B3D28"/>')
        parts.append(f'<rect x="{bx + rng.randint(2, 12)}" y="{rng.randint(58, 68)}" width="3" height="3" fill="#9E7454"/>')
        # Grass cap + pixel overhang
        gcol = rng.choice(["#5BA335", "#65AD3A", "#70B237"])
        parts.append(f'<rect x="{bx}" y="46" width="20" height="8" fill="{gcol}"/>')
        parts.append(f'<rect x="{bx}" y="46" width="20" height="2" fill="#84CC46"/>')
        for ox in (0, 7, 14):
            oh = rng.choice([2, 4, 6])
            parts.append(f'<rect x="{bx + ox}" y="54" width="5" height="{oh}" fill="{gcol}"/>')
        # Tiny surface plants / grass tufts
        if rng.random() < 0.24 and not (340 < bx < 780):
            parts.append(f'<rect x="{bx + 6}" y="41" width="2" height="5" fill="#70B237"/>')
            parts.append(f'<rect x="{bx + 10}" y="43" width="2" height="3" fill="#84CC46"/>')
            if rng.random() < 0.4:
                fcol = rng.choice(["#FFD700", "#FF5555", "#55FFFF"])
                parts.append(f'<rect x="{bx + 5}" y="39" width="4" height="3" fill="{fcol}"/>')

    # Dark transition rim into cavern
    parts.append('<rect x="0" y="76" width="1120" height="4" fill="#3B2B1F"/>')

    # Wooden Mineshaft Header Sign (centered)
    parts.append('<rect x="372" y="10" width="376" height="44" fill="#000000" opacity="0.45"/>')
    parts.append('<rect x="368" y="6" width="376" height="44" fill="#5C3B21" stroke="#2D1B0D" stroke-width="3"/>')
    parts.append('<rect x="371" y="9" width="370" height="38" fill="#7C5230"/>')
    parts.append('<rect x="371" y="9" width="370" height="3" fill="#9E6E44"/>')
    parts.append('<rect x="375" y="13" width="4" height="4" fill="#FFD700"/>')
    parts.append('<rect x="733" y="13" width="4" height="4" fill="#FFD700"/>')
    parts.append('<rect x="375" y="40" width="4" height="4" fill="#FFD700"/>')
    parts.append('<rect x="733" y="40" width="4" height="4" fill="#FFD700"/>')
    parts.append(
        f'<text x="556" y="28" text-anchor="middle" font-family="{MONO}" font-size="16" font-weight="bold" fill="#FFF7B0">'
        f"DEEP ORE MINE // {xml_esc(username)}</text>"
    )
    parts.append(
        f'<text x="556" y="43" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="bold" fill="#D8F3C8">'
        f"365-DAY CONTRIBUTION MINING WORLD</text>"
    )
    parts.append("</g>")
    return "\n".join(parts)


def build_hud(metrics: dict[str, Any]) -> str:
    parts = [
        '<g shape-rendering="crispEdges">',
        # Outer HUD frame
        '<rect x="16" y="86" width="1088" height="140" fill="#0B0F17" stroke="#2D3748" stroke-width="2"/>',
        '<rect x="18" y="88" width="1084" height="2" fill="#80FF00" opacity="0.55"/>',
    ]

    # Top row: 5 live stat cards
    stat_cards = [
        ("TOTAL CONTRIBUTIONS", f"{metrics['total_contributions']:,}", f"{metrics['start_date'].strftime('%b %-d \'%y')} – {metrics['end_date'].strftime('%b %-d \'%y')}", "#55FFFF"),
        ("ACTIVE DAYS", f"{metrics['active_days']:,}", f"{metrics['active_days']}/{metrics['total_days']} days ({round(100 * metrics['active_days'] / max(1, metrics['total_days']))}%)", "#00FF7F"),
        ("CURRENT STREAK", f"{metrics['current_streak']}d", metrics["current_range"], "#FFD700"),
        ("LONGEST STREAK (365d)", f"{metrics['longest_streak']}d", metrics["longest_range"], "#FF9900"),
        ("HIGHEST DAY", f"{metrics['highest_count']:,}", metrics["highest_date"], "#FF3333"),
    ]
    cw, cg = 206, 9
    sx0 = 26
    for i, (label, val, sub, col) in enumerate(stat_cards):
        cx = sx0 + i * (cw + cg)
        parts.append(f'<rect x="{cx}" y="96" width="{cw}" height="46" fill="#131924" stroke="#273142" stroke-width="1"/>')
        parts.append(f'<rect x="{cx}" y="96" width="{cw}" height="2" fill="{col}" opacity="0.75"/>')
        parts.append(
            f'<text x="{cx + 10}" y="110" font-family="{MONO}" font-size="9" font-weight="bold" fill="#9CA3AF">{xml_esc(label)}</text>'
        )
        parts.append(
            f'<text x="{cx + 10}" y="130" font-family="{MONO}" font-size="18" font-weight="bold" fill="{col}">{xml_esc(val)}</text>'
        )
        parts.append(
            f'<text x="{cx + cw - 8}" y="134" text-anchor="end" font-family="{MONO}" font-size="8" font-weight="bold" fill="#7D8590">{xml_esc(sub)}</text>'
        )

    # Middle row: 6 ore collected counters
    ow, og = 171, 8
    ox0 = 26
    for i, ore in enumerate(ORE_ORDER):
        cx = ox0 + i * (ow + og)
        meta = ORE_META[ore]
        cnt = metrics["ore_counts"][ore]
        parts.append(f'<rect x="{cx}" y="149" width="{ow}" height="28" fill="#131924" stroke="#273142" stroke-width="1"/>')
        parts.append(f'<use href="#blk-{ore}" x="{cx + 7}" y="155"/>')
        parts.append(
            f'<text x="{cx + 30}" y="167" font-family="{MONO}" font-size="11" font-weight="bold" fill="{meta["color"]}">{meta["label"].upper()}</text>'
        )
        parts.append(
            f'<text x="{cx + ow - 10}" y="168" text-anchor="end" font-family="{MONO}" font-size="14" font-weight="bold" fill="#FFFFFF">{cnt}</text>'
        )

    # Bottom row: Animated XP Progress Bar (clearly marked as custom gamification)
    parts.append('<rect x="26" y="184" width="1068" height="36" fill="#131924" stroke="#273142" stroke-width="1"/>')
    # Level badge
    parts.append('<rect x="34" y="191" width="84" height="22" fill="#172A12" stroke="#80FF00" stroke-width="2"/>')
    parts.append(
        f'<text x="76" y="206" text-anchor="middle" font-family="{MONO}" font-size="12" font-weight="bold" fill="#80FF00">'
        f"LVL {metrics['level']}</text>"
    )
    parts.append(
        f'<text x="128" y="195" font-family="{MONO}" font-size="9" font-weight="bold" fill="#9CA3AF">'
        f"CUSTOM GAMIFICATION XP  (1 contrib = 10 XP  |  1,000 XP = 1 Lv)</text>"
    )
    parts.append(
        f'<text x="1084" y="195" text-anchor="end" font-family="{MONO}" font-size="9.5" font-weight="bold" fill="#B8FF59">'
        f"{metrics['total_xp']:,} XP  •  {metrics['xp_in_level']:,}/1,000 XP to LVL {metrics['level'] + 1}</text>"
    )
    # Bar trough
    bar_x, bar_y, bar_w, bar_h = 128, 199, 956, 14
    fill_w = max(4, int(round(metrics["xp_progress"] * bar_w))) if metrics["xp_in_level"] > 0 else 0
    parts.append(f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="2" fill="#0A1109" stroke="#2E4A22" stroke-width="1"/>')
    if fill_w > 0:
        parts.append(f'<rect x="{bar_x}" y="{bar_y}" width="{fill_w}" height="{bar_h}" rx="2" fill="url(#xpGrad)"/>')
        # Subtle animated XP shimmer sweep
        parts.append('<g clip-path="url(#xpClip)">')
        parts.append(
            f'<rect x="{bar_x - 80}" y="{bar_y}" width="80" height="{bar_h}" fill="url(#xpSweep)">'
            f'<animate attributeName="x" values="{bar_x - 80};{bar_x + fill_w + 20};{bar_x + fill_w + 20}" '
            f'keyTimes="0;0.55;1" dur="3.6s" repeatCount="indefinite"/>'
            "</rect>"
        )
        parts.append("</g>")
    # Segment dividers
    for tx in range(bar_x + 48, bar_x + bar_w, 48):
        parts.append(f'<rect x="{tx}" y="{bar_y + 1}" width="2" height="{bar_h - 2}" fill="#0A1109" opacity="0.55"/>')

    # Floating tiny XP orbs rising from bar
    for ox, dur, beg in ((220, "2.8s", "0s"), (490, "3.3s", "1.1s"), (780, "2.6s", "0.6s")):
        parts.append(
            f'<rect x="{ox}" y="198" width="3" height="3" fill="#80FF00" opacity="0">'
            f'<animate attributeName="y" values="198;180" dur="{dur}" begin="{beg}" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0.9;0" dur="{dur}" begin="{beg}" repeatCount="indefinite"/>'
            "</rect>"
        )

    parts.append("</g>")
    return "\n".join(parts)


def build_cavern_and_grid(weeks: list[list[tuple[dt.date, int] | None]]) -> str:
    rng = random.Random(22)
    parts = [
        '<rect x="0" y="232" width="1120" height="208" fill="url(#cavernGrad)"/>',
        '<g shape-rendering="crispEdges">',
    ]
    # Subtle underground stone tiles
    for tx in range(0, 1120, 32):
        for ty in range(236, 438, 32):
            c = rng.choice(["#131822", "#111620", "#151B26"])
            parts.append(f'<rect x="{tx + 1}" y="{ty + 1}" width="30" height="30" fill="{c}"/>')

    # Timber crossbeam & side supports
    parts.append('<rect x="14" y="234" width="1092" height="14" fill="#6E4728" stroke="#2D1B0D" stroke-width="2"/>')
    parts.append('<rect x="16" y="236" width="1088" height="3" fill="#9A6B42"/>')
    for px in (16, 1082):
        parts.append(f'<rect x="{px}" y="246" width="22" height="194" fill="#6E4728" stroke="#2D1B0D" stroke-width="2"/>')
        parts.append(f'<rect x="{px + 2}" y="246" width="4" height="194" fill="#8C5F38"/>')
        # Diagonal brace beams at top corners
        if px < 100:
            parts.append('<rect x="38" y="248" width="18" height="6" fill="#5C3B21"/>')
            parts.append('<rect x="38" y="254" width="10" height="6" fill="#5C3B21"/>')
        else:
            parts.append('<rect x="1064" y="248" width="18" height="6" fill="#5C3B21"/>')
            parts.append('<rect x="1072" y="254" width="10" height="6" fill="#5C3B21"/>')

    # Hanging lanterns (gently swinging from beam)
    for lx, beg in ((60, "0s"), (1060, "1.2s")):
        parts.append(
            f'<g transform="translate({lx}, 248)">'
            f'<g>'
            f'<animateTransform attributeName="transform" type="rotate" values="-5;5;-5" dur="3.6s" begin="{beg}" repeatCount="indefinite"/>'
            f'<circle cx="0" cy="24" r="24" fill="url(#lanternGlow)"/>'
            f'<rect x="-1" y="0" width="2" height="12" fill="#4B5563"/>'
            f'<rect x="-5" y="12" width="10" height="3" fill="#2A2F3A"/>'
            f'<rect x="-4" y="15" width="8" height="10" fill="#FFE066"/>'
            f'<rect x="-2" y="17" width="4" height="6" fill="#FFFBE0"/>'
            f'<rect x="-5" y="25" width="10" height="3" fill="#2A2F3A"/>'
            f"</g>"
            f"</g>"
        )

    # Pillar torches with flickering flames & embers
    for tx in (44, 1072):
        parts.append(f'<circle cx="{tx + 2}" cy="340" r="28" fill="url(#torchGlow)"><animate attributeName="opacity" values="0.8;1;0.75;0.95;0.8" dur="0.9s" repeatCount="indefinite"/></circle>')
        parts.append(f'<rect x="{tx}" y="344" width="4" height="18" fill="#8C5F38"/>')
        parts.append(f'<rect x="{tx - 2}" y="338" width="8" height="7" fill="#FF6600"/>')
        parts.append(f'<rect x="{tx}" y="339" width="4" height="4" fill="#FFF7A8"><animate attributeName="opacity" values="1;0.6;0.95;0.7;1" dur="0.65s" repeatCount="indefinite"/></rect>')
        parts.append(
            f'<rect x="{tx + 1}" y="336" width="2" height="2" fill="#FFD700" opacity="0">'
            f'<animate attributeName="y" values="336;312" dur="1.7s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0.95;0" dur="1.7s" repeatCount="indefinite"/>'
            "</rect>"
        )

    # Underground glowing crystals in lower cavern corners
    parts.append('<rect x="44" y="420" width="5" height="16" fill="#8B5CF6"/><rect x="49" y="425" width="4" height="11" fill="#C084FC"/><rect x="53" y="429" width="3" height="7" fill="#F3E8FF"/>')
    parts.append('<rect x="1064" y="422" width="5" height="14" fill="#1DB3C0"/><rect x="1069" y="418" width="4" height="18" fill="#55FFFF"/><rect x="1073" y="426" width="3" height="10" fill="#D8FFFF"/>')

    # --- Contribution Calendar Grid (reusable <use href="#blk-..."/>) ---
    num_cols = len(weeks)
    cell, gap = 16, 2
    pitch = cell + gap
    grid_w = num_cols * pitch - gap
    x0 = (1120 - grid_w) // 2 + 12  # Slight shift right for weekday labels
    y0 = 278

    # Inner dark backing behind grid
    parts.append(f'<rect x="{x0 - 6}" y="{y0 - 6}" width="{grid_w + 12}" height="{7 * pitch - gap + 12}" fill="#090C11" stroke="#2D3748" stroke-width="2"/>')

    # Weekday labels (Mon, Wed, Fri)
    for dow, label in ((0, "Sun"), (1, "Mon"), (2, "Tue"), (3, "Wed"), (4, "Thu"), (5, "Fri"), (6, "Sat")):
        if dow in (1, 3, 5):
            ly = y0 + dow * pitch + 12
            parts.append(
                f'<text x="{x0 - 11}" y="{ly}" text-anchor="end" font-family="{MONO}" font-size="9" font-weight="bold" fill="#8B949E">{label}</text>'
            )

    # Month labels aligned to month-start columns (skip close overlaps < 3 cols)
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    last_month = None
    last_col = -10
    for c_idx, col in enumerate(weeks):
        first_valid = next((item for item in col if item is not None), None)
        if first_valid is None:
            continue
        m = first_valid[0].month
        if m != last_month and c_idx - last_col >= 3:
            mx = x0 + c_idx * pitch
            parts.append(
                f'<text x="{mx}" y="266" font-family="{MONO}" font-size="10" font-weight="bold" fill="#D0D7DE">{months[m - 1]}</text>'
            )
            last_col = c_idx
        last_month = m

    # Render blocks using reusable <use> templates + subtle non-blocking glints
    for c_idx, col in enumerate(weeks):
        for r_idx, item in enumerate(col):
            if item is None:
                continue  # Incomplete first/last week slot left empty cleanly
            d_obj, count = item
            ore = classify_ore(count)
            bx = x0 + c_idx * pitch
            by = y0 + r_idx * pitch
            parts.append(f'<use href="#blk-{ore}" x="{bx}" y="{by}"/>')

            if ore == "redstone":
                dur = f"{1.6 + (c_idx % 4) * 0.25:.2f}s"
                parts.append(
                    f'<use href="#ov-redstone" x="{bx}" y="{by}" opacity="0.25">'
                    f'<animate attributeName="opacity" values="0.15;0.95;0.15" dur="{dur}" repeatCount="indefinite"/>'
                    "</use>"
                )
            elif ore == "diamond":
                beg = f"{(c_idx % 5) * 0.45:.2f}s"
                parts.append(
                    f'<use href="#ov-diamond" x="{bx}" y="{by}" opacity="0.15">'
                    f'<animate attributeName="opacity" values="0.05;1;0.05;0.05" keyTimes="0;0.18;0.36;1" dur="2.8s" begin="{beg}" repeatCount="indefinite"/>'
                    "</use>"
                )
            elif ore == "emerald":
                beg = f"{(c_idx % 4) * 0.55:.2f}s"
                parts.append(
                    f'<use href="#ov-emerald" x="{bx}" y="{by}" opacity="0.35">'
                    f'<animate attributeName="opacity" values="0.15;0.9;0.15" dur="2.4s" begin="{beg}" repeatCount="indefinite"/>'
                    "</use>"
                )

    # Color-coded 7-tier Ore Legend centered below grid
    legend_y = 414
    legend_items = ("stone", "coal", "iron", "gold", "redstone", "diamond", "emerald")
    item_w = 128
    leg_start_x = (1120 - len(legend_items) * item_w) // 2 + 12
    parts.append('<rect x="96" y="408" width="948" height="26" fill="#0B0F17" opacity="0.88" stroke="#273142" stroke-width="1"/>')
    for i, ore in enumerate(legend_items):
        lx = leg_start_x + i * item_w
        meta = ORE_META[ore]
        parts.append(f'<use href="#blk-{ore}" x="{lx}" y="{legend_y - 1}"/>')
        parts.append(
            f'<text x="{lx + 22}" y="{legend_y + 11}" font-family="{MONO}" font-size="10" font-weight="bold" fill="{meta["color"]}">'
            f'{meta["label"]} <tspan fill="#9CA3AF">{meta["range"]}</tspan></text>'
        )

    parts.append("</g>")
    return "\n".join(parts)


def build_mining_platform() -> str:
    parts = [
        '<rect x="0" y="440" width="1120" height="94" fill="#0C1018"/>',
        '<g shape-rendering="crispEdges">',
        # Timber alcove platform deck (y=498..512)
        '<rect x="16" y="498" width="1088" height="14" fill="#7C5230" stroke="#2D1B0D" stroke-width="2"/>',
        '<rect x="18" y="500" width="1084" height="3" fill="#9E6E44"/>',
        # Support stilts underneath
    ]
    for sx in range(44, 1080, 128):
        parts.append(f'<rect x="{sx}" y="512" width="16" height="22" fill="#5C3B21" stroke="#2D1B0D" stroke-width="1"/>')

    # Steel mining rails along platform (x=40..940, y=491..498)
    for tx in range(44, 938, 18):
        parts.append(f'<rect x="{tx}" y="494" width="10" height="4" fill="#4A2E17"/>')
    parts.append('<rect x="40" y="491" width="898" height="3" fill="#9CA3AF"/>')
    parts.append('<rect x="40" y="491" width="898" height="1" fill="#E5E7EB"/>')

    # Animated Ore-Filled Minecart rolling smoothly along rails
    parts.append(
        '<g>'
        '<animateTransform attributeName="transform" type="translate" values="840,470;110,470;840,470" dur="18s" repeatCount="indefinite"/>'
        # Heaped ore chunks inside cart
        '<rect x="8" y="-3" width="10" height="7" fill="#FFD700"/>'
        '<rect x="19" y="-5" width="10" height="9" fill="#55FFFF"/>'
        '<rect x="30" y="-2" width="9" height="6" fill="#00FF7F"/>'
        # Steel cart body
        '<rect x="2" y="2" width="44" height="16" fill="#6E7887" stroke="#1F2937" stroke-width="2"/>'
        '<rect x="5" y="4" width="38" height="3" fill="#9AA3B2"/>'
        '<rect x="4" y="13" width="40" height="3" fill="#4A525E"/>'
        # Rolling wheels
        '<rect x="8" y="17" width="8" height="6" fill="#1F2937" stroke="#9AA3B2" stroke-width="1"/>'
        '<rect x="32" y="17" width="8" height="6" fill="#1F2937" stroke="#9AA3B2" stroke-width="1"/>'
        # Floating XP particle above cart
        '<rect x="22" y="-10" width="4" height="4" fill="#80FF00" opacity="0">'
        '<animate attributeName="y" values="-8;-28" dur="2.1s" repeatCount="indefinite"/>'
        '<animate attributeName="opacity" values="0;0.95;0" dur="2.1s" repeatCount="indefinite"/>'
        "</rect>"
        "</g>"
    )

    # Custom Original Pixel-Art Miner Avatar walking along platform with swinging pickaxe
    parts.append(
        '<g>'
        '<animateTransform attributeName="transform" type="translate" values="180,452;710,452;180,452" dur="15s" repeatCount="indefinite"/>'
        # Headlamp soft light cone
        '<polygon points="20,9 54,0 54,22" fill="#FFE680" opacity="0.16"/>'
        # Hard-hat + glowing headlamp
        '<rect x="4" y="2" width="16" height="6" fill="#FFD700" stroke="#7A5200" stroke-width="1"/>'
        '<rect x="17" y="4" width="4" height="3" fill="#FFFFFF"/>'
        # Face
        '<rect x="5" y="8" width="14" height="10" fill="#E6B892" stroke="#3D2614" stroke-width="1"/>'
        '<rect x="12" y="11" width="3" height="2" fill="#1F2937"/>'
        # Denim overalls & torso
        '<rect x="4" y="18" width="16" height="16" fill="#3B82F6" stroke="#1E3A8A" stroke-width="1"/>'
        '<rect x="6" y="19" width="12" height="5" fill="#F97316"/>'
        # Boots (subtle walking bob)
        '<rect x="5" y="34" width="6" height="6" fill="#252525"><animate attributeName="y" values="34;32;34" dur="0.5s" repeatCount="indefinite"/></rect>'
        '<rect x="13" y="34" width="6" height="6" fill="#252525"><animate attributeName="y" values="32;34;32" dur="0.5s" repeatCount="indefinite"/></rect>'
        # Swinging crystal pickaxe (positioned cleanly in front of miner)
        '<g transform="translate(22, 22)">'
        '<animateTransform attributeName="transform" type="rotate" values="10;56;10" dur="0.55s" repeatCount="indefinite" additive="sum"/>'
        '<rect x="0" y="-12" width="3" height="18" fill="#8C5F38"/>'
        '<rect x="-6" y="-15" width="15" height="4" fill="#55FFFF" stroke="#0C4A52" stroke-width="1"/>'
        '<rect x="5" y="-13" width="3" height="2" fill="#FFFFFF"/>'
        "</g>"
        # Small mining dust/spark particles
        '<rect x="30" y="24" width="3" height="3" fill="#55FFFF" opacity="0">'
        '<animate attributeName="x" values="26;42" dur="0.9s" repeatCount="indefinite"/>'
        '<animate attributeName="y" values="22;36" dur="0.9s" repeatCount="indefinite"/>'
        '<animate attributeName="opacity" values="0;1;0" dur="0.9s" repeatCount="indefinite"/>'
        "</rect>"
        '<rect x="34" y="18" width="2" height="2" fill="#FFD700" opacity="0">'
        '<animate attributeName="x" values="28;46" dur="1.2s" begin="0.3s" repeatCount="indefinite"/>'
        '<animate attributeName="y" values="18;8" dur="1.2s" begin="0.3s" repeatCount="indefinite"/>'
        '<animate attributeName="opacity" values="0;1;0" dur="1.2s" begin="0.3s" repeatCount="indefinite"/>'
        "</rect>"
        "</g>"
    )

    # Pixel-art Treasure Chest on right alcove that occasionally opens
    cx, cy = 984, 464
    parts.append('<rect x="960" y="492" width="96" height="6" fill="#5C3B21"/>')
    # Golden treasure glow (pulses when chest opens)
    parts.append(
        f'<circle cx="{cx + 22}" cy="{cy + 6}" r="30" fill="url(#chestGlow)" opacity="0">'
        f'<animate attributeName="opacity" values="0;0;0.95;0.95;0;0" keyTimes="0;0.55;0.62;0.82;0.88;1" dur="8s" repeatCount="indefinite"/>'
        "</circle>"
    )
    # Chest base
    parts.append(f'<rect x="{cx}" y="{cy + 12}" width="44" height="18" fill="#8C5F38" stroke="#2D1B0D" stroke-width="2"/>')
    parts.append(f'<rect x="{cx + 2}" y="{cy + 14}" width="40" height="4" fill="#FFD700"/>')
    # Chest lock clasp
    parts.append(f'<rect x="{cx + 18}" y="{cy + 12}" width="8" height="9" fill="#FFD700" stroke="#7A5200" stroke-width="1"/>')
    # Animated Chest Lid (lifts gently every 8s)
    parts.append(
        f'<g transform="translate({cx}, {cy + 12})">'
        f'<animateTransform attributeName="transform" type="rotate" values="0;0;-42;-42;0;0" keyTimes="0;0.55;0.62;0.82;0.88;1" dur="8s" repeatCount="indefinite" additive="sum"/>'
        f'<rect x="0" y="-12" width="44" height="12" fill="#A67246" stroke="#2D1B0D" stroke-width="2"/>'
        f'<rect x="2" y="-10" width="40" height="3" fill="#C99260"/>'
        f'<rect x="18" y="-3" width="8" height="4" fill="#FFD700"/>'
        f"</g>"
    )

    # Tiny sparkles rising when chest opens
    for dx, beg in ((10, "4.9s"), (22, "5.1s"), (34, "5.3s")):
        parts.append(
            f'<rect x="{cx + dx}" y="{cy + 10}" width="3" height="3" fill="#FFD700" opacity="0">'
            f'<animate attributeName="y" values="{cy + 10};{cy - 18}" dur="1.4s" begin="{beg}" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;1;0;0" keyTimes="0;0.25;0.55;1" dur="8s" begin="{beg}" repeatCount="indefinite"/>'
            "</rect>"
        )

    parts.append("</g>")
    return "\n".join(parts)


def build_achievements(metrics: dict[str, Any]) -> str:
    ach = metrics["achievements"]
    unlocked_list = [a for a in ach if a["unlocked"]]
    parts = [
        '<g shape-rendering="crispEdges">',
        '<rect x="16" y="540" width="1088" height="104" fill="#0B0F17" stroke="#2D3748" stroke-width="2"/>',
        '<rect x="18" y="542" width="1084" height="2" fill="#FFD700" opacity="0.65"/>',
        f'<text x="28" y="560" font-family="{MONO}" font-size="11" font-weight="bold" fill="#FFD700">'
        f"ACHIEVEMENTS  •  365-DAY PERIOD ({metrics['start_date'].isoformat()} → {metrics['end_date'].isoformat()})  •  "
        f'<tspan fill="#80FF00">{metrics["unlocked_count"]}/{len(ach)} UNLOCKED</tspan></text>',
    ]

    # Animated Achievement Toast Badge in top-right (cycles unlocked achievements)
    if unlocked_list:
        n_u = len(unlocked_list)
        toast_dur = max(6.0, n_u * 3.0)
        parts.append('<rect x="814" y="546" width="278" height="20" fill="#18221A" stroke="#80FF00" stroke-width="1"/>')
        for idx, a in enumerate(unlocked_list):
            t0 = idx / n_u
            t1 = (idx + 1) / n_u
            if idx == 0:
                kt = f"0;{t1:.4f};1"
                vals = "1;0;0"
            elif idx == n_u - 1:
                kt = f"0;{t0:.4f};1"
                vals = "0;1;1"
            else:
                kt = f"0;{t0:.4f};{t1:.4f};1"
                vals = "0;1;0;0"
            parts.append(
                f'<text x="953" y="560" text-anchor="middle" font-family="{MONO}" font-size="9.5" font-weight="bold" fill="#80FF00" opacity="{1 if idx == 0 else 0}">'
                f'<animate attributeName="opacity" dur="{toast_dur:.1f}s" repeatCount="indefinite" calcMode="discrete" keyTimes="{kt}" values="{vals}"/>'
                f'★ UNLOCKED: {xml_esc(a["title"])}</text>'
            )

    # Row 1: 6 badges (y=570), Row 2: 5 badges (y=606)
    row_layouts = [(ach[:6], 570, 171, 9), (ach[6:], 606, 207, 9)]
    for row_items, ry, bw, bg in row_layouts:
        bx0 = 26
        for i, a in enumerate(row_items):
            bx = bx0 + i * (bw + bg)
            unlocked = a["unlocked"]
            if unlocked:
                fill, stroke, title_col, sub_col = "#131D29", a["color"], "#FFFFFF", "#B8C4D4"
                icon_id = a["icon"]
                status_mark = "✓"
            else:
                fill, stroke, title_col, sub_col = "#16181D", "#4B5563", "#7B828E", "#5A606B"
                icon_id = "locked"
                status_mark = "🔒"

            parts.append(f'<rect x="{bx}" y="{ry}" width="{bw}" height="30" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
            # Icon
            if icon_id in ORE_META and unlocked:
                parts.append(f'<use href="#blk-{icon_id}" x="{bx + 6}" y="{ry + 7}"/>')
                txt_x = bx + 28
            else:
                parts.append(f'<use href="#ico-{icon_id}" x="{bx + 6}" y="{ry + 8}"/>')
                txt_x = bx + 26

            parts.append(
                f'<text x="{txt_x}" y="{ry + 13}" font-family="{MONO}" font-size="9.5" font-weight="bold" fill="{title_col}">{xml_esc(a["title"])}</text>'
            )
            parts.append(
                f'<text x="{txt_x}" y="{ry + 24}" font-family="{MONO}" font-size="8" font-weight="bold" fill="{sub_col}">{xml_esc(a["rule"])}</text>'
            )
            if unlocked:
                parts.append(
                    f'<text x="{bx + bw - 6}" y="{ry + 14}" text-anchor="end" font-family="{MONO}" font-size="10" font-weight="bold" fill="{a["color"]}">{status_mark}</text>'
                )

    parts.append("</g>")
    return "\n".join(parts)


def build_lava_and_bedrock() -> str:
    rng = random.Random(33)
    parts = [
        '<g clip-path="url(#lavaClip)" shape-rendering="crispEdges">',
        '<rect x="0" y="652" width="1120" height="34" fill="url(#lavaGrad)"/>',
        # Scrolling lava wave highlight strip (seamless 1120px loop)
        '<g>',
        '<animateTransform attributeName="transform" type="translate" from="0 0" to="-160 0" dur="6s" repeatCount="indefinite"/>',
    ]
    for lx in range(0, 1320, 40):
        parts.append(f'<rect x="{lx}" y="654" width="24" height="5" fill="#FFAA00"/>')
        parts.append(f'<rect x="{lx + 10}" y="664" width="18" height="4" fill="#FFD700" opacity="0.7"/>')
        parts.append(f'<rect x="{lx + 24}" y="672" width="14" height="5" fill="#D93800"/>')
    parts.append("</g>")

    # Bubbling lava specks
    for _ in range(18):
        bx = rng.randint(12, 1100)
        by = rng.randint(656, 676)
        dur = f"{rng.uniform(1.4, 2.8):.2f}s"
        beg = f"{rng.uniform(0, 2.0):.2f}s"
        parts.append(
            f'<rect x="{bx}" y="{by}" width="8" height="5" fill="#FFE066" opacity="0.5">'
            f'<animate attributeName="opacity" values="0.2;1;0.2" dur="{dur}" begin="{beg}" repeatCount="indefinite"/>'
            "</rect>"
        )
    parts.append("</g>")

    # Bedrock Foundation (y=684..710, exact #252525 base + multi-shade blocks)
    parts.append('<g shape-rendering="crispEdges">')
    for bx in range(0, 1120, 20):
        for by in (684, 698):
            bcol = rng.choice(["#252525", "#1F1F1F", "#2E2E2E", "#191919"])
            parts.append(f'<rect x="{bx}" y="{by}" width="20" height="14" fill="{bcol}"/>')
            for _ in range(3):
                px = bx + rng.randint(0, 15)
                py = by + rng.randint(0, 9)
                sc = rng.choice(["#101010", "#3F3F3F", "#4F4F4F", "#2A2A2A"])
                parts.append(f'<rect x="{px}" y="{py}" width="5" height="5" fill="{sc}"/>')
    parts.append("</g>")
    return "\n".join(parts)


def render_svg(days: list[tuple[dt.date, int]], username: str) -> tuple[str, dict[str, Any]]:
    metrics = compute_metrics(days)
    weeks = group_calendar_weeks(days)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 710" width="100%" role="img" '
        f'aria-label="Dynamic Minecraft-inspired 365-day contribution mining world for {xml_esc(username)}">',
        f"<title>Daily Mining Activity — {xml_esc(username)}</title>",
        build_defs(),
        '<g clip-path="url(#frameClip)">',
        '<rect x="0" y="0" width="1120" height="710" fill="#10141C"/>',
        build_surface_layer(username),
        build_hud(metrics),
        build_cavern_and_grid(weeks),
        build_mining_platform(),
        build_achievements(metrics),
        build_lava_and_bedrock(),
        "</g>",
        '<rect x="1" y="1" width="1118" height="708" rx="8" fill="none" stroke="#3A4252" stroke-width="2"/>',
        "</svg>",
    ]
    svg = "\n".join(parts)
    ET.fromstring(svg)  # strict XML validation before saving
    return svg, metrics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Minecraft-inspired contribution mining graph SVG.")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USER", DEFAULT_USER))
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--require-token",
        action="store_true",
        help="Require GITHUB_TOKEN and strictly use GitHub GraphQL API (fail loudly on errors).",
    )
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    try:
        days, source = fetch_contributions(args.username, token, require_token=args.require_token)
    except Exception as exc:
        print(f"[error] Failed to fetch contributions for '{args.username}': {exc}", file=sys.stderr)
        if args.output.exists():
            print(f"[info] Preserving existing SVG at {args.output}", file=sys.stderr)
        return 1

    if len(days) != 365:
        print(f"[error] Expected 365 contribution days, got {len(days)}; preserving {args.output}", file=sys.stderr)
        return 1

    svg, metrics = render_svg(days, args.username)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg, encoding="utf-8")

    print(
        f"Generated {args.output} ({len(svg):,} bytes) via {source} | "
        f"period={metrics['start_date']}..{metrics['end_date']} ({metrics['total_days']}d) | "
        f"total={metrics['total_contributions']} active={metrics['active_days']} "
        f"cur_streak={metrics['current_streak']} max_streak={metrics['longest_streak']} "
        f"highest={metrics['highest_count']} ({metrics['highest_date']}) | "
        f"xp={metrics['total_xp']} lvl={metrics['level']} ({metrics['xp_in_level']}/1000) | "
        f"ores={metrics['ore_counts']} | achievements={metrics['unlocked_count']}/{len(metrics['achievements'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
