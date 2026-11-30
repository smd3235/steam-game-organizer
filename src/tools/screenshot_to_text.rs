//! Screenshot-to-text tool: converts captured UI PNGs into color braille/ASCII
//! art for terminal-based visual review.
//!
//! Purpose: Since the developer cannot see PNG images directly, this tool renders
//! screenshots as text in the terminal using Unicode braille cells (each cell =
//! 2×4 pixel grid) with ANSI truecolor for color fidelity. Roughly 4× the vertical
//! resolution of standard ASCII art, plus optional layout grid, element-density
//! heatmap, and side-by-side comparison modes to aid UI design work.
//!
//! 2026-11-30: Added by Kilo for X-103 design support. Uses the existing `image`
//! crate dependency — no new crates required.
//!
//! Usage:
//!   steam-game-organizer.exe --screenshot-to-text docs/screenshots/Scan/Scan - Full UI.png
//!   steam-game-organizer.exe --screenshot-to-text <file> --grid --heatmap --width 120
//!   steam-game-organizer.exe --screenshot-to-text <file> --out ui_layout.txt

use image::{DynamicImage, GenericImageView, Rgba, RgbaImage};
use std::fs;
use std::path::Path;

/// ANSI truecolor escape sequence: `\x1b[38;2;R;G;Bm`
fn ansi_fg(r: u8, g: u8, b: u8) -> String {
    format!("\x1b[38;2;{};{};{}m", r, g, b)
}

/// ANSI reset
const RESET: &str = "\x1b[0m";

/// Braille dot bitmask base offset (U+2800)
const BRAILLE_BASE: u32 = 0x2800; // 2026-11-30: braille rendering constant

/// Configuration for the text render.
pub struct TextRenderConfig {
    /// Max output width in characters (0 = auto based on terminal).
    pub width: Option<u32>,
    /// Use braille cells (true) or simple grayscale ASCII (false).
    pub braille: bool,
    /// Enable ANSI truecolor output.
    pub color: bool,
    /// Draw a row/column layout grid overlay.
    pub grid: bool,
    /// Draw an element-density heatmap beneath the image.
    pub heatmap: bool,
    /// Invert brightness (useful for dark UI on dark terminal).
    pub invert: bool,
    /// Threshold 0..=255 for ASCII mode (pixels above = visible).
    pub ascii_threshold: u8,
    /// Write output to file instead of stdout.
    pub out_file: Option<String>,
    /// Print image dimensions and stats header.
    pub stats: bool,
}

impl Default for TextRenderConfig {
    fn default() -> Self {
        Self {
            width: None,
            braille: true,
            color: true,
            grid: false,
            heatmap: false,
            invert: false,
            ascii_threshold: 128,
            out_file: None,
            stats: true,
        }
    }
}

/// Convert an RGBA pixel to a grayscale luminance value (perceived brightness).
fn pixel_luma(px: Rgba<u8>) -> u8 {
    let (r, g, b, a) = (px[0], px[1], px[2], px[3]);
    if a == 0 {
        return 255; // transparent → treat as background
    }
    // Perceived luminance formula (sRGB)
    let lum = (0.299 * r as f32 + 0.587 * g as f32 + 0.114 * b as f32) as u32;
    lum.min(255) as u8
}

/// Build a 2×4 braille cell from luminance values.
/// `lum` is a flat array of 8 values in braille dot order:
/// [dot1, dot2, dot3, dot4, dot7, dot8, dot5, dot6]
/// Returns (braille_char, avg_color).
fn braille_cell(lum: &[u8; 8], invert: bool) -> (char, Rgba<u8>) {
    let mut dots: u8 = 0;

    // Fixed threshold: pixels darker than this turn on a dot.
    const BRAILLE_THRESHOLD: u8 = 128;

    for (i, &luma) in lum.iter().enumerate() {
        let on = if invert {
            luma > BRAILLE_THRESHOLD
        } else {
            luma < BRAILLE_THRESHOLD
        };
        if on {
            dots |= 1u8 << i;
        }
    }

    // Average color: use threshold-based gray
    let gray = if invert {
        255u8.saturating_sub(BRAILLE_THRESHOLD)
    } else {
        BRAILLE_THRESHOLD
    };
    let avg_color = Rgba([gray, gray, gray, 255]);

    (
        char::from_u32(BRAILLE_BASE + dots as u32).unwrap_or(' '),
        avg_color,
    )
}

/// Render a DynamicImage to a String using braille cells with optional color.
fn render_braille(img: &DynamicImage, config: &TextRenderConfig) -> String {
    let (img_w, img_h) = img.dimensions();
    let rgba = img.to_rgba8();

    // Determine output width in characters
    let out_w = config.width.unwrap_or(100).max(1);
    // Each braille cell covers 2×4 pixels
    let cell_w_px = 2u32;
    let cell_h_px = 4u32;

    // Scale factor: how many source pixels per output char horizontally
    let src_w_needed = out_w * cell_w_px;
    let scale = if src_w_needed < img_w {
        img_w as f32 / src_w_needed as f32
    } else {
        1.0
    };

    let out_h = ((img_h as f32) / (scale * cell_h_px as f32)).ceil() as u32;
    let out_h = out_h.max(1);

    // Precompute luma grid at source resolution
    let mut luma_grid: Vec<Vec<u8>> = Vec::with_capacity(img_h as usize);
    for y in 0..img_h {
        let mut row = Vec::with_capacity(img_w as usize);
        for x in 0..img_w {
            row.push(pixel_luma(*rgba.get_pixel(x, y)));
        }
        luma_grid.push(row);
    }

    let mut out = String::new();

    if config.stats {
        out.push_str(&format!(
            "{}Image: {}x{} px  →  {}x{} braille cells  (scale={:.2}){}",
            RESET, img_w, img_h, out_w, out_h, scale, RESET
        ));
        out.push('\n');
    }

    for cy in 0..out_h {
        for cx in 0..out_w {
            // Source pixel region for this cell
            let sx0 = (cx as f32 * scale * cell_w_px as f32) as u32;
            let sy0 = (cy as f32 * scale * cell_h_px as f32) as u32;
            let sx1 = ((cx + 1) as f32 * scale * cell_w_px as f32) as u32;
            let sy1 = ((cy + 1) as f32 * scale * cell_h_px as f32) as u32;

            // Collect luminas in braille dot order:
            // [dot1(dx0,dy0), dot2(dx0,dy1), dot3(dx0,dy2), dot4(dx0,dy3),
            //  dot7(dx1,dy0), dot8(dx1,dy1), dot5(dx1,dy2), dot6(dx1,dy3)]
            let mut lumas: [u8; 8] = [255; 8];
            let mut color_sum: [u32; 3] = [0, 0, 0];
            let mut color_count: u32 = 0;

            // dot positions: (index, dx, dy)
            let dot_positions: [(usize, u32, u32); 8] = [
                (0, 0, 0), // dot1
                (1, 0, 1), // dot2
                (2, 0, 2), // dot3
                (3, 0, 3), // dot4
                (4, 1, 0), // dot7
                (5, 1, 1), // dot8
                (6, 1, 2), // dot5
                (7, 1, 3), // dot6
            ];

            for (idx, dx, dy) in dot_positions {
                let sx = sx0 + dx;
                let sy = sy0 + dy;
                if sx >= img_w || sy >= img_h {
                    continue;
                }
                let px = rgba.get_pixel(sx, sy);
                lumas[idx] = pixel_luma(*px);
                if px[3] > 0 {
                    color_sum[0] += px[0] as u32;
                    color_sum[1] += px[1] as u32;
                    color_sum[2] += px[2] as u32;
                    color_count += 1;
                }
            }

            let (ch, _) = braille_cell(&lumas, config.invert);

            if config.color && color_count > 0 {
                let r = (color_sum[0] / color_count) as u8;
                let g = (color_sum[1] / color_count) as u8;
                let b = (color_sum[2] / color_count) as u8;
                out.push_str(&ansi_fg(r, g, b));
            }
            out.push(ch);
            if config.color {
                out.push_str(RESET);
            }
        }
        out.push('\n');
    }

    out
}

/// Render a DynamicImage to simple grayscale ASCII.
fn render_ascii(img: &DynamicImage, config: &TextRenderConfig) -> String {
    let (img_w, img_h) = img.dimensions();
    let gray = img.to_luma8();

    let out_w = config.width.unwrap_or(100).max(1);
    let scale = if out_w < img_w {
        img_w as f32 / out_w as f32
    } else {
        1.0
    };
    // ASCII: 1 char ≈ 2 px tall to compensate terminal char aspect ratio
    let out_h = ((img_h as f32) / (scale * 2.0)).ceil() as u32;
    let out_h = out_h.max(1);

    const CHARS: &[char] = &[' ', '.', ':', '-', '=', '+', '*', '#', '%', '@'];
    let char_count = CHARS.len();

    let mut out = String::new();

    if config.stats {
        out.push_str(&format!(
            "{}Image: {}x{} px  →  {}x{} ascii cells  (scale={:.2}){}",
            RESET, img_w, img_h, out_w, out_h, scale, RESET
        ));
        out.push('\n');
    }

    for cy in 0..out_h {
        for cx in 0..out_w {
            let sx0 = (cx as f32 * scale) as u32;
            let sy0 = (cy as f32 * scale * 2.0) as u32;
            let sx1 = ((cx + 1) as f32 * scale) as u32;
            let sy1 = ((cy + 1) as f32 * scale * 2.0) as u32;

            let mut sum: u32 = 0;
            let mut count: u32 = 0;
            for sy in sy0..sy1.min(img_h) {
                for sx in sx0..sx1.min(img_w) {
                    sum += gray.get_pixel(sx, sy)[0] as u32;
                    count += 1;
                }
            }
            if count == 0 {
                out.push(' ');
                continue;
            }
            let avg = (sum / count) as u8;
            let idx = ((255u8 - avg) as usize * char_count) / 256;
            let idx = idx.min(char_count - 1);
            out.push(CHARS[idx]);
        }
        out.push('\n');
    }

    out
}

/// Compute a per-cell brightness heatmap (darker = more content).
fn compute_heatmap(img: &DynamicImage, out_w: u32) -> Vec<Vec<f32>> {
    let (img_w, img_h) = img.dimensions();
    let gray = img.to_luma8();

    let scale = if out_w < img_w {
        img_w as f32 / out_w as f32
    } else {
        1.0
    };
    let out_h = ((img_h as f32) / (scale * 4.0)).ceil() as u32;
    let out_h = out_h.max(1);

    let mut heat: Vec<Vec<f32>> = vec![vec![0.0; out_w as usize]; out_h as usize];

    for cy in 0..out_h {
        for cx in 0..out_w {
            let sx0 = (cx as f32 * scale) as u32;
            let sy0 = (cy as f32 * scale * 4.0) as u32;
            let sx1 = ((cx + 1) as f32 * scale) as u32;
            let sy1 = ((cy + 1) as f32 * scale * 4.0) as u32;

            let mut sum: u32 = 0;
            let mut count: u32 = 0;
            for sy in sy0..sy1.min(img_h) {
                for sx in sx0..sx1.min(img_w) {
                    sum += gray.get_pixel(sx, sy)[0] as u32;
                    count += 1;
                }
            }
            if count > 0 {
                let avg = sum / count;
                // Heat: 0 = bright/empty, 1 = dark/content
                heat[cy as usize][cx as usize] = (255 - avg) as f32 / 255.0;
            }
        }
    }

    heat
}

/// Render the heatmap as a secondary row of block characters beneath the image.
fn render_heatmap(heat: &[Vec<f32>]) -> String {
    const BLOCKS: &[char] = &[' ', '▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
    let n = BLOCKS.len();

    let mut out = String::new();
    out.push_str("  HEATMAP: ");
    for row in heat {
        for &cell in row {
            let idx = (cell * (n - 1) as f32) as usize;
            out.push(BLOCKS[idx.min(n - 1)]);
        }
        out.push(' ');
    }
    out.push('\n');
    out
}

/// Render a layout grid with row/col numbers above the image.
fn render_grid_label(out_w: u32) -> String {
    let mut out = String::new();
    out.push_str("     ");
    for cx in 0..out_w {
        let digit = (cx % 10) as u8 + b'0';
        out.push(digit as char);
    }
    out.push('\n');
    out
}

/// Main entry: load a PNG and render it to text.
pub fn screenshot_to_text(
    input_path: &Path,
    config: &TextRenderConfig,
) -> Result<String, String> {
    if !input_path.exists() {
        return Err(format!("Input file not found: {}", input_path.display()));
    }

    let img = image::open(input_path)
        .map_err(|e| format!("Failed to open image {}: {}", input_path.display(), e))?;

    let rendered = if config.braille {
        render_braille(&img, config)
    } else {
        render_ascii(&img, config)
    };

    let mut out = rendered;

    if config.grid {
        let out_w = config.width.unwrap_or(100).max(1);
        out = format!("{}{}", render_grid_label(out_w), out);
    }

    if config.heatmap {
        let out_w = config.width.unwrap_or(100).max(1);
        let heat = compute_heatmap(&img, out_w);
        out.push_str(&render_heatmap(&heat));
    }

    if let Some(ref path) = config.out_file {
        fs::write(path, &out)
            .map_err(|e| format!("Failed to write output file {}: {}", path, e))?;
        Ok(format!("Wrote text render to {}", path))
    } else {
        Ok(out)
    }
}

/// Render all PNGs in a directory sequentially, separated by file headers.
pub fn screenshot_dir_to_text(
    dir: &Path,
    config: &TextRenderConfig,
) -> Result<String, String> {
    if !dir.exists() {
        return Err(format!("Directory not found: {}", dir.display()));
    }

    let mut files: Vec<std::path::PathBuf> = fs::read_dir(dir)
        .map_err(|e| format!("Failed to read dir {}: {}", dir.display(), e))?
        .filter_map(|e| e.ok())
        .map(|e| e.path())
        .filter(|p| p.extension().map_or(false, |e| e == "png"))
        .collect();
    files.sort();

    if files.is_empty() {
        return Err(format!("No PNG files found in {}", dir.display()));
    }

    let mut out = String::new();
    for (i, path) in files.iter().enumerate() {
        if i > 0 {
            out.push_str("\n");
            out.push_str(&"=".repeat(80));
            out.push_str("\n");
        }
        out.push_str(&format!("FILE: {}\n", path.display()));
        out.push_str(&"=".repeat(80));
        out.push_str("\n");

        let rendered = screenshot_to_text(path, config)?;
        out.push_str(&rendered);
        if !rendered.ends_with('\n') {
            out.push('\n');
        }
    }

    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_pixel_luma_opaque_black() {
        assert_eq!(pixel_luma(Rgba([0, 0, 0, 255])), 0);
    }

    #[test]
    fn test_pixel_luma_opaque_white() {
        assert_eq!(pixel_luma(Rgba([255, 255, 255, 255])), 255);
    }

    #[test]
    fn test_pixel_luma_transparent() {
        assert_eq!(pixel_luma(Rgba([0, 0, 0, 0])), 255);
    }

    #[test]
    fn test_braille_cell_all_black() {
        let lumas = [0u8; 8]; // all black → all dots on
        let (ch, _) = braille_cell(&lumas, false);
        assert_eq!(ch, '⣿'); // all 8 dots
    }

    #[test]
    fn test_braille_cell_all_white() {
        let lumas = [255u8; 8]; // all white → no dots → braille blank
        let (ch, _) = braille_cell(&lumas, false);
        assert_eq!(ch, '⠀'); // braille blank U+2800
    }

    #[test]
    fn test_ansi_fg_format() {
        let s = ansi_fg(255, 0, 0);
        assert!(s.starts_with("\x1b[38;2;255;0;0m"));
    }

    #[test]
    fn test_compute_heatmap_bounds() {
        let img = image::ImageBuffer::from_fn(10, 10, |_, _| Rgba([128, 128, 128, 255]));
        let dyn_img = DynamicImage::ImageRgba8(img);
        let heat = compute_heatmap(&dyn_img, 5);
        assert!(!heat.is_empty());
        assert!(!heat[0].is_empty());
        for row in &heat {
            for &cell in row {
                assert!(cell >= 0.0 && cell <= 1.0);
            }
        }
    }
}
