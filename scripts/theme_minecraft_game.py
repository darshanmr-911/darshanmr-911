#!/usr/bin/env python3
"""Reskin abozanona/pacman-contribution-graph dark SVG into pure-vector Minecraft theme.

Preserves the exact 1166x184 layout, symmetric maze, center Mob Spawner House,
month labels, and all frames of real Pac-Man AI gameplay while replacing:
  - All 21 base64 ghost PNG <symbol>s -> crisp 20x20 Minecraft Mob sprites
  - <path id="pacman"> -> upright 20x20 Pixel Steve with swinging Gold Pickaxe
  - Rounded tiles (rx="5") -> blocky Minecraft tiles (rx="1")
  - White walls -> crisp quartz-stone #e6edf3
"""

from __future__ import annotations

import pathlib
import re
import sys
import xml.etree.ElementTree as ET

DIR_OFFSETS = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}


def magma_cube_svg(direction: str) -> str:
    dx, dy = DIR_OFFSETS[direction]
    return (
        '<g shape-rendering="crispEdges">'
        '<rect x="2" y="2" width="16" height="16" fill="#FF3B3B" stroke="#5C0B0B" stroke-width="1.2"/>'
        '<rect x="3" y="3" width="14" height="2" fill="#FF7766"/>'
        '<rect x="2" y="9" width="16" height="2" fill="#7A1111"/>'
        f'<rect x="{5 + dx}" y="{5 + dy}" width="3" height="2" fill="#FFE066"/>'
        f'<rect x="{12 + dx}" y="{5 + dy}" width="3" height="2" fill="#FFE066"/>'
        '<rect x="4" y="13" width="12" height="2" fill="#FF9900"/>'
        '<rect x="6" y="15" width="3" height="2" fill="#FFE066"/>'
        '<rect x="11" y="15" width="3" height="2" fill="#FFE066"/>'
        "</g>"
    )


def charged_creeper_svg(direction: str) -> str:
    dx, dy = DIR_OFFSETS[direction]
    return (
        '<g shape-rendering="crispEdges">'
        '<rect x="1" y="1" width="18" height="18" fill="none" stroke="#A8FFFF" stroke-width="1.2" opacity="0.9"/>'
        '<rect x="2" y="2" width="16" height="16" fill="#4AEDD9" stroke="#0C4A52" stroke-width="1.1"/>'
        '<rect x="3" y="3" width="14" height="2" fill="#9EFFF4"/>'
        f'<rect x="{4 + dx}" y="{5 + dy}" width="4" height="4" fill="#0B191C"/>'
        f'<rect x="{12 + dx}" y="{5 + dy}" width="4" height="4" fill="#0B191C"/>'
        f'<rect x="{8 + dx}" y="{9 + dy}" width="4" height="4" fill="#0B191C"/>'
        f'<rect x="{6 + dx}" y="{11 + dy}" width="2" height="5" fill="#0B191C"/>'
        f'<rect x="{12 + dx}" y="{11 + dy}" width="2" height="5" fill="#0B191C"/>'
        "</g>"
    )


def pink_axolotl_svg(direction: str) -> str:
    dx, dy = DIR_OFFSETS[direction]
    return (
        '<g shape-rendering="crispEdges">'
        # External pink gills on both sides
        '<rect x="0" y="5" width="3" height="2" fill="#E03A8C"/>'
        '<rect x="0" y="9" width="3" height="2" fill="#E03A8C"/>'
        '<rect x="0" y="13" width="3" height="2" fill="#E03A8C"/>'
        '<rect x="17" y="5" width="3" height="2" fill="#E03A8C"/>'
        '<rect x="17" y="9" width="3" height="2" fill="#E03A8C"/>'
        '<rect x="17" y="13" width="3" height="2" fill="#E03A8C"/>'
        # Head body
        '<rect x="2" y="3" width="16" height="14" rx="1" fill="#FF7EB6" stroke="#8C1D53" stroke-width="1.1"/>'
        '<rect x="3" y="4" width="14" height="2" fill="#FFB3D4"/>'
        # Cute directional dark eyes + smile
        f'<rect x="{5 + dx}" y="{8 + dy}" width="2.5" height="3" fill="#1F0A14"/>'
        f'<rect x="{12.5 + dx}" y="{8 + dy}" width="2.5" height="3" fill="#1F0A14"/>'
        '<rect x="7" y="13" width="6" height="1.5" fill="#B52B6B"/>'
        "</g>"
    )


def blaze_svg(direction: str) -> str:
    dx, dy = DIR_OFFSETS[direction]
    return (
        '<g shape-rendering="crispEdges">'
        # Core head
        '<rect x="3" y="2" width="14" height="11" fill="#FF9900" stroke="#7A3800" stroke-width="1.1"/>'
        '<rect x="4" y="3" width="12" height="2" fill="#FFD95A"/>'
        f'<rect x="{5 + dx}" y="{6 + dy}" width="3" height="2.5" fill="#FFFF66"/>'
        f'<rect x="{12 + dx}" y="{6 + dy}" width="3" height="2.5" fill="#FFFF66"/>'
        # Floating golden blaze rods
        '<rect x="1" y="11" width="2.5" height="7" fill="#FFD95A"/>'
        '<rect x="6" y="14" width="2.5" height="5" fill="#FFAA00"/>'
        '<rect x="11.5" y="14" width="2.5" height="5" fill="#FFAA00"/>'
        '<rect x="16.5" y="11" width="2.5" height="7" fill="#FFD95A"/>'
        "</g>"
    )


def scared_slime_svg() -> str:
    return (
        '<g shape-rendering="crispEdges">'
        '<rect x="2" y="2" width="16" height="16" fill="#2563EB" stroke="#1E3A8A" stroke-width="1.2"/>'
        '<rect x="3" y="3" width="14" height="3" fill="#93C5FD"/>'
        '<rect x="5" y="7" width="3" height="3" fill="#FFFFFF"/>'
        '<rect x="12" y="7" width="3" height="3" fill="#FFFFFF"/>'
        '<rect x="4" y="13" width="2" height="2" fill="#FFFFFF"/>'
        '<rect x="7" y="12" width="2" height="2" fill="#FFFFFF"/>'
        '<rect x="10" y="13" width="2" height="2" fill="#FFFFFF"/>'
        '<rect x="13" y="12" width="2" height="2" fill="#FFFFFF"/>'
        "</g>"
    )


def floating_eyes_svg(direction: str) -> str:
    dx, dy = DIR_OFFSETS[direction]
    return (
        '<g shape-rendering="crispEdges">'
        f'<rect x="{3 + dx}" y="{8 + dy}" width="5" height="4" fill="#FFFFFF"/>'
        f'<rect x="{4 + dx}" y="{9 + dy}" width="3" height="2" fill="#E040FB"/>'
        f'<rect x="{12 + dx}" y="{8 + dy}" width="5" height="4" fill="#FFFFFF"/>'
        f'<rect x="{13 + dx}" y="{9 + dy}" width="3" height="2" fill="#E040FB"/>'
        "</g>"
    )


def build_symbol_map() -> dict[str, str]:
    symbols: dict[str, str] = {}
    for d in ("up", "down", "left", "right"):
        symbols[f"ghost-blinky-{d}"] = magma_cube_svg(d)
        symbols[f"ghost-inky-{d}"] = charged_creeper_svg(d)
        symbols[f"ghost-pinky-{d}"] = pink_axolotl_svg(d)
        symbols[f"ghost-clyde-{d}"] = blaze_svg(d)
        symbols[f"ghost-eyes-{d}"] = floating_eyes_svg(d)
    symbols["ghost-scared"] = scared_slime_svg()
    return symbols


def remap_aura_fill(raw_anim: str) -> str:
    color_map = {
        "yellow": "#FFD70000",
        "red": "#C76BFF88",
        "#80808064": "#FF3B3B66",
    }

    def repl_values(match: re.Match[str]) -> str:
        vals = [color_map.get(v.strip(), "#FFD70000") for v in match.group(1).split(";")]
        return f'values="{";".join(vals)}"'

    return re.sub(r'values="([^"]+)"', repl_values, raw_anim, count=1)


def replace_pacman_with_steve(svg: str) -> str:
    m = re.search(r'<path id="pacman".*?</path>', svg, flags=re.S)
    if not m:
        raise ValueError('Could not find <path id="pacman">...</path> in input SVG')
    block = m.group(0)

    # Extract exact 959-frame translate animation
    tr_match = re.search(
        r'<animateTransform[^>]*type="translate"[^>]*/>|<animateTransform[^>]*type="translate"[^>]*>.*?</animateTransform>',
        block,
        flags=re.S,
    )
    if not tr_match:
        raise ValueError("Could not find translate <animateTransform> inside pacman element")
    translate_anim = tr_match.group(0)

    # Extract original power-up / hit fill animation and remap to subtle backing aura
    fill_match = re.search(
        r'<animate[^>]*attributeName="fill"[^>]*/>|<animate[^>]*attributeName="fill"[^>]*>.*?</animate>',
        block,
        flags=re.S,
    )
    aura_anim = remap_aura_fill(fill_match.group(0)) if fill_match else ""

    steve_group = (
        '<g id="pacman" shape-rendering="crispEdges">'
        f"{translate_anim}"
        # Subtle backing aura (transparent normally, purple glow on power-up, red flash on hit)
        '<rect x="0" y="0" width="20" height="20" rx="2" fill="#FFD70000">'
        f"{aura_anim}"
        "</rect>"
        # Upright 20x20 Pixel Steve
        '<rect x="3" y="1" width="14" height="11" fill="#F2C094" stroke="#3D2614" stroke-width="1"/>'
        '<rect x="3" y="1" width="14" height="4" fill="#5C3A21"/>'
        '<rect x="5" y="6" width="2.5" height="2.5" fill="#1F2937"/>'
        '<rect x="12.5" y="6" width="2.5" height="2.5" fill="#1F2937"/>'
        '<rect x="8" y="9" width="4" height="1.5" fill="#9E6240"/>'
        # Bright cyan tunic & sleeves
        '<rect x="4" y="12" width="12" height="7" fill="#00C4D4" stroke="#0B4F57" stroke-width="0.9"/>'
        '<rect x="6" y="16" width="8" height="3" fill="#2A3A8C"/>'
        # Swinging Gold Pickaxe
        '<g transform="translate(15, 11)">'
        '<animateTransform attributeName="transform" type="rotate" values="-26;24;-26" dur="0.34s" repeatCount="indefinite" additive="sum"/>'
        '<rect x="-1" y="-6" width="2" height="11" fill="#8C6239"/>'
        '<rect x="-5" y="-8" width="10" height="3" fill="#FFD700"/>'
        '<rect x="-6" y="-6" width="2" height="2" fill="#FFAA00"/>'
        '<rect x="4" y="-6" width="2" height="2" fill="#FFF7A8"/>'
        "</g>"
        "</g>"
    )
    return svg[: m.start()] + steve_group + svg[m.end() :]


def theme_svg(raw: str) -> str:
    # 1. Make root <svg> responsive with viewBox="0 0 W H" width="100%"
    def fix_root(match: re.Match[str]) -> str:
        tag = match.group(0)
        wm = re.search(r'width="(\d+)"', tag)
        hm = re.search(r'height="(\d+)"', tag)
        vw = wm.group(1) if wm else "1166"
        vh = hm.group(1) if hm else "184"
        tag = re.sub(r'\s*width="[^"]*"', "", tag)
        tag = re.sub(r'\s*height="[^"]*"', "", tag)
        tag = re.sub(r'\s*viewBox="[^"]*"', "", tag)
        return (
            tag[:-1]
            + f' width="100%" viewBox="0 0 {vw} {vh}" role="img"'
            + ' aria-label="Minecraft-themed Pac-Man Contribution Game">'
        )

    svg = re.sub(r"<svg\b[^>]*>", fix_root, raw, count=1)

    # 2. Replace all 21 <symbol id="ghost-..."> definitions with crisp Minecraft Mobs
    symbol_map = build_symbol_map()
    replaced_ids: set[str] = set()

    def repl_symbol(match: re.Match[str]) -> str:
        sym_id = match.group(1)
        if sym_id in symbol_map:
            replaced_ids.add(sym_id)
            return f'<symbol id="{sym_id}" viewBox="0 0 20 20">{symbol_map[sym_id]}</symbol>'
        return match.group(0)

    svg = re.sub(
        r'<symbol id="(ghost-[^"]+)"[^>]*>.*?</symbol>',
        repl_symbol,
        svg,
        flags=re.S,
    )
    missing = set(symbol_map) - replaced_ids
    if missing:
        raise ValueError(f"Missing expected ghost symbols: {sorted(missing)}")

    # 3. Replace <path id="pacman">...</path> with upright Pixel Steve + Gold Pickaxe
    svg = replace_pacman_with_steve(svg)

    # 4. Crisp blocky Minecraft tiles (rx="5" -> rx="1") and quartz-stone walls (#ffffff -> #e6edf3)
    svg = re.sub(r'(<rect id="c-[^"]+"[^>]*?)\brx="5"', r'\1rx="1"', svg)
    svg = re.sub(r'(<rect id="w[hv]-[^"]+"[^>]*?)\bfill="#ffffff"', r'\1fill="#e6edf3"', svg)

    # 5. Update <desc> metadata
    svg = re.sub(
        r"<desc>.*?</desc>",
        "<desc>Minecraft-themed contribution maze game (reskinned from pacman-contribution-graph)</desc>",
        svg,
        count=1,
        flags=re.S,
    )

    # Sanity-check XML validity
    ET.fromstring(svg)
    return svg


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(f"Usage: {sys.argv[0]} <input_pacman_dark.svg> <output_minecraft.svg>")
    src = pathlib.Path(sys.argv[1])
    dst = pathlib.Path(sys.argv[2])
    out = theme_svg(src.read_text(encoding="utf-8"))
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(out, encoding="utf-8")
    print(f"Reskinned {src} -> {dst} ({len(out):,} bytes)")


if __name__ == "__main__":
    main()
