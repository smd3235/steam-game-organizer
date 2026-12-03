"""Screenshot-to-text tool: converts captured UI PNGs into color braille/ASCII
art for terminal-based visual review.

Since the developer cannot see PNG images directly, this tool renders
screenshots as text in the terminal using Unicode braille cells (each cell =
2x4 pixel grid) with ANSI truecolor for color fidelity. Roughly 4x the vertical
resolution of standard ASCII art, plus optional layout grid, element-density
heatmap, and side-by-side comparison modes to aid UI design work.

Usage:
    python tools/screenshot_to_text.py <file> [--grid --heatmap --width 120]
    python tools/screenshot_to_text.py <file> --out ui_layout.txt
    python tools/screenshot_to_text.py docs/screenshots/  # render all PNGs in dir

2026-12-03: Ported from Rust `src/tools/screenshot_to_text.rs`.
Uses Pillow (PIL) — already a project dependency — no new crates required.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402  (import after sys.path insert)

# ANSI truecolor escape sequence: `\x1b[38;2;R;G;Bm`
ANSI_FG = "\x1b[38;2;{};{};{}m"
RESET = "\x1b[0m"

# Braille dot bitmask base offset (U+2800)
BRAILLE_BASE = 0x2800  # 2026-11-30: braille rendering constant

# Braille dot positions: (index, dx, dy) within a 2x4 cell
# dot1(dx0,dy0), dot2(dx0,dy1), dot3(dx0,dy2), dot4(dx0,dy3),
# dot7(dx1,dy0), dot8(dx1,dy1), dot5(dx1,dy2), dot6(dx1,dy3)
BRAILLE_DOT_POSITIONS = [
    (0, 0, 0),  # dot1
    (1, 0, 1),  # dot2
    (2, 0, 2),  # dot3
    (3, 0, 3),  # dot4
    (4, 1, 0),  # dot7
    (5, 1, 1),  # dot8
    (6, 1, 2),  # dot5
    (7, 1, 3),  # dot6
]

BRAILLE_THRESHOLD = 128

# ASCII grayscale ramp: 10 levels from space to @
ASCII_CHARS = [" ", ".", ":", "-", "=", "+", "*", "#", "%", "@"]

# Heatmap block characters: 0 = bright/empty, 8 = dark/content
HEATMAP_BLOCKS = [" ", "▁", "▂", "▃", "▄", "▅", "▆", "▇", "█"]


@dataclass
class TextRenderConfig:
    """Configuration for the text render."""
    width: int | None = None
    braille: bool = True
    color: bool = True
    grid: bool = False
    heatmap: bool = False
    invert: bool = False
    ascii_threshold: int = 128
    out_file: str | None = None
    stats: bool = True


def pixel_luma(px: tuple[int, int, int, int]) -> int:
    """Convert an RGBA pixel to a grayscale luminance value (perceived brightness)."""
    r, g, b, a = px
    if a == 0:
        return 255  # transparent → treat as background
    # Perceived luminance formula (sRGB)
    return int(0.299 * r + 0.587 * g + 0.114 * b)


def braille_cell(lumas: list[int], invert: bool = False) -> tuple[str, tuple[int, int, int]]:
    """Build a 2x4 braille cell from 8 luminance values.

    Returns (braille_char, avg_color).
    """
    dots = 0

    for i, (_, _dx, _dy) in enumerate(BRAILLE_DOT_POSITIONS):
        luma = lumas[i]
        on = luma > BRAILLE_THRESHOLD if invert else luma < BRAILLE_THRESHOLD
        if on:
            dots |= 1 << i

    # Average color from non-transparent pixels in the cell
    # (caller passes lumas already filtered; we reconstruct from threshold)
    gray = 255 - BRAILLE_THRESHOLD if invert else BRAILLE_THRESHOLD
    avg_color = (gray, gray, gray)

    return chr(BRAILLE_BASE + dots), avg_color


def render_braille(img: Image.Image, config: TextRenderConfig) -> str:
    """Render a PIL Image to a String using braille cells with optional color."""
    img_w, img_h = img.size
    rgba = img.convert("RGBA")

    out_w = config.width or 100
    cell_w_px = 2
    cell_h_px = 4

    src_w_needed = out_w * cell_w_px
    scale = img_w / src_w_needed if src_w_needed < img_w else 1.0

    out_h = max(1, int((img_h / (scale * cell_h_px)) + 0.999))  # ceil

    # Precompute luma grid at source resolution
    luma_grid: list[list[int]] = []
    for y in range(img_h):
        row = []
        for x in range(img_w):
            row.append(pixel_luma(rgba.getpixel((x, y))))
        luma_grid.append(row)

    out: list[str] = []

    if config.stats:
        out.append(f"{RESET}Image: {img_w}x{img_h} px  ->  {out_w}x{out_h} braille cells  (scale={scale:.2f}){RESET}")
        out.append("")

    for cy in range(out_h):
        line: list[str] = []
        for cx in range(out_w):
            sx0 = int(cx * scale * cell_w_px)
            sy0 = int(cy * scale * cell_h_px)

            # Collect luminas in braille dot order
            lumas: list[int] = [255] * 8
            color_sum = [0, 0, 0]
            color_count = 0

            for idx, dx, dy in BRAILLE_DOT_POSITIONS:
                sx = sx0 + dx
                sy = sy0 + dy
                if sx >= img_w or sy >= img_h:
                    continue
                px = rgba.getpixel((sx, sy))
                lumas[idx] = pixel_luma(px)
                if px[3] > 0:
                    color_sum[0] += px[0]
                    color_sum[1] += px[1]
                    color_sum[2] += px[2]
                    color_count += 1

            ch, _ = braille_cell(lumas, config.invert)

            if config.color and color_count > 0:
                r = color_sum[0] // color_count
                g = color_sum[1] // color_count
                b = color_sum[2] // color_count
                line.append(ANSI_FG.format(r, g, b))
                line.append(ch)
                line.append(RESET)
            else:
                line.append(ch)

        out.append("".join(line))

    return "\n".join(out)


def render_ascii(img: Image.Image, config: TextRenderConfig) -> str:
    """Render a PIL Image to simple grayscale ASCII."""
    img_w, img_h = img.size
    gray = img.convert("L")

    out_w = config.width or 100
    scale = img_w / out_w if out_w < img_w else 1.0
    # ASCII: 1 char ≈ 2 px tall to compensate terminal char aspect ratio
    out_h = max(1, int((img_h / (scale * 2.0)) + 0.999))

    char_count = len(ASCII_CHARS)
    out: list[str] = []

    if config.stats:
        out.append(f"{RESET}Image: {img_w}x{img_h} px  ->  {out_w}x{out_h} ascii cells  (scale={scale:.2f}){RESET}")
        out.append("")

    for cy in range(out_h):
        line: list[str] = []
        for cx in range(out_w):
            sx0 = int(cx * scale)
            sy0 = int(cy * scale * 2.0)
            sx1 = int((cx + 1) * scale)
            sy1 = int((cy + 1) * scale * 2.0)

            total = 0
            count = 0
            for sy in range(sy0, min(sy1, img_h)):
                for sx in range(sx0, min(sx1, img_w)):
                    total += gray.getpixel((sx, sy))
                    count += 1

            if count == 0:
                line.append(" ")
                continue
            avg = total // count
            idx = ((255 - avg) * char_count) // 256
            idx = min(idx, char_count - 1)
            line.append(ASCII_CHARS[idx])

        out.append("".join(line))

    return "\n".join(out)


def compute_heatmap(img: Image.Image, out_w: int) -> list[list[float]]:
    """Compute a per-cell brightness heatmap (darker = more content)."""
    img_w, img_h = img.size
    gray = img.convert("L")

    scale = img_w / out_w if out_w < img_w else 1.0
    out_h = max(1, int((img_h / (scale * 4.0)) + 0.999))

    heat: list[list[float]] = [[0.0] * out_w for _ in range(out_h)]

    for cy in range(out_h):
        for cx in range(out_w):
            sx0 = int(cx * scale)
            sy0 = int(cy * scale * 4.0)
            sx1 = int((cx + 1) * scale)
            sy1 = int((cy + 1) * scale * 4.0)

            total = 0
            count = 0
            for sy in range(sy0, min(sy1, img_h)):
                for sx in range(sx0, min(sx1, img_w)):
                    total += gray.getpixel((sx, sy))
                    count += 1
            if count > 0:
                avg = total // count
                # Heat: 0 = bright/empty, 1 = dark/content
                heat[cy][cx] = (255 - avg) / 255.0

    return heat


def render_heatmap(heat: list[list[float]]) -> str:
    """Render the heatmap as a secondary row of block characters beneath the image."""
    n = len(HEATMAP_BLOCKS)
    out: list[str] = ["  HEATMAP: "]
    for row in heat:
        for cell in row:
            idx = int(cell * (n - 1))
            out.append(HEATMAP_BLOCKS[min(idx, n - 1)])
        out.append(" ")
    return "".join(out)


def render_grid_label(out_w: int) -> str:
    """Render a layout grid with row/col numbers above the image."""
    out = ["     "]
    for cx in range(out_w):
        out.append(str(cx % 10))
    return "".join(out) + "\n"


def screenshot_to_text(input_path: Path, config: TextRenderConfig) -> str:
    """Load a PNG and render it to text."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    img = Image.open(input_path)

    rendered = render_braille(img, config) if config.braille else render_ascii(img, config)

    out = rendered

    if config.grid:
        out_w = config.width or 100
        out = render_grid_label(out_w) + out

    if config.heatmap:
        out_w = config.width or 100
        heat = compute_heatmap(img, out_w)
        out = out + "\n" + render_heatmap(heat)

    if config.out_file:
        Path(config.out_file).write_text(out, encoding="utf-8")
        return f"Wrote text render to {config.out_file}"
    return out


def screenshot_dir_to_text(dir_path: Path, config: TextRenderConfig) -> str:
    """Render all PNGs in a directory sequentially, separated by file headers."""
    if not dir_path.exists():
        raise FileNotFoundError(f"Directory not found: {dir_path}")

    files = sorted(p for p in dir_path.iterdir() if p.suffix.lower() == ".png")
    if not files:
        raise FileNotFoundError(f"No PNG files found in {dir_path}")

    out_parts: list[str] = []
    for i, path in enumerate(files):
        if i > 0:
            out_parts.append("")
            out_parts.append("=" * 80)
            out_parts.append("")
        out_parts.append(f"FILE: {path}")
        out_parts.append("=" * 80)
        rendered = screenshot_to_text(path, config)
        out_parts.append(rendered)

    return "\n".join(out_parts)


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Render PNG screenshots as terminal braille/ASCII text."
    )
    parser.add_argument("input", help="Input PNG file or directory of PNGs")
    parser.add_argument("--width", type=int, default=None, help="Max output width in characters")
    parser.add_argument("--no-braille", action="store_true", help="Use ASCII instead of braille")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI truecolor")
    parser.add_argument("--grid", action="store_true", help="Draw layout grid overlay")
    parser.add_argument("--heatmap", action="store_true", help="Draw element-density heatmap")
    parser.add_argument("--invert", action="store_true", help="Invert brightness")
    parser.add_argument("--ascii-threshold", type=int, default=128, help="ASCII threshold 0-255")
    parser.add_argument("--out", default=None, help="Write output to file instead of stdout")
    parser.add_argument("--no-stats", action="store_true", help="Suppress stats header")

    args = parser.parse_args()

    config = TextRenderConfig(
        width=args.width,
        braille=not args.no_braille,
        color=not args.no_color,
        grid=args.grid,
        heatmap=args.heatmap,
        invert=args.invert,
        ascii_threshold=args.ascii_threshold,
        out_file=args.out,
        stats=not args.no_stats,
    )

    input_path = Path(args.input)
    try:
        result = (
            screenshot_dir_to_text(input_path, config)
            if input_path.is_dir()
            else screenshot_to_text(input_path, config)
        )
        print(result)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
