//! Screenshot gallery viewer tool: generates an HTML gallery page to browse
//! all captured screenshots under docs/screenshots/.
//!
//! X-103: Screenshot gallery viewer (Medium) — Web page to browse all captured screenshots.
//!
//! Scans the screenshots directory recursively, groups PNG files by view
//! (Scan, Review, Organize, Artwork, Done, Setup) and by type (Full UI,
//! Composite, Side-by-Side, grids, regions), then emits a single self-contained
//! HTML page with clickable thumbnails that can be opened in any browser.
//!
//! 2026-11-30: Added by Kilo — implements TODO_UI_FIXES.md item X-103. No new
//! crate dependency; HTML is built with string formatting to keep the tool
//! dependency-free.

use std::path::{Path, PathBuf};
use std::process::Command;

/// Categorizes a screenshot PNG by its filename pattern.
#[derive(Clone, Debug, PartialEq, Eq, Ord, PartialOrd, Copy)]
enum ScreenshotType {
    FullUI,
    Composite,
    SideBySide,
    Grid,
    Region,
    Other,
}

impl std::fmt::Display for ScreenshotType {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ScreenshotType::FullUI => write!(f, "Full UI"),
            ScreenshotType::Composite => write!(f, "4x4 Composite"),
            ScreenshotType::SideBySide => write!(f, "Side-by-Side"),
            ScreenshotType::Grid => write!(f, "Grid Quadrant"),
            ScreenshotType::Region => write!(f, "Region Crop"),
            ScreenshotType::Other => write!(f, "Other"),
        }
    }
}

/// Classifies a screenshot file path into a view name and screenshot type.
/// The view name is derived from the top-level directory under the screenshots
/// root (e.g. docs/screenshots/Scan/... → "Scan").
fn classify_screenshot(path: &Path, screenshots_root: &Path) -> Option<(String, ScreenshotType)> {
    let rel = path.strip_prefix(screenshots_root).ok()?;
    let mut components = rel.components();
    let first = components.next()?;
    let view_name = first.as_os_str().to_string_lossy().to_string();

    let file_name = path.file_name()?.to_string_lossy();
    let lower = file_name.to_lowercase();

    let screenshot_type = if lower.contains("full ui") || lower.contains("fullwindow") {
        ScreenshotType::FullUI
    } else if lower.contains("side-by-side") || lower.contains("side_by_side") {
        ScreenshotType::SideBySide
    } else if lower.contains("composite") {
        ScreenshotType::Composite
    } else if lower.contains("- quad -") || lower.contains("quad") {
        ScreenshotType::Grid
    } else if lower.contains("- region -") || lower.contains("region") {
        ScreenshotType::Region
    } else {
        ScreenshotType::Other
    };

    Some((view_name, screenshot_type))
}

/// Collects all screenshot PNGs under `root`, grouped by view then by type.
fn collect_screenshots(root: &Path) -> Result<Vec<(String, ScreenshotType, PathBuf)>, String> {
    let mut items: Vec<(String, ScreenshotType, PathBuf)> = Vec::new();
    if !root.exists() {
        return Ok(items);
    }
    for entry in walkdir::WalkDir::new(root).into_iter() {
        let entry = entry.map_err(|e| format!("WalkDir error: {}", e))?;
        let path = entry.path();
        if path.extension().map_or(false, |e| e == "png") {
            if let Some((view, stype)) = classify_screenshot(path, root) {
                items.push((view, stype, path.to_path_buf()));
            }
        }
    }
    items.sort_by(|a, b| {
        a.0.cmp(&b.0)
            .then_with(|| a.1.cmp(&b.1))
            .then_with(|| a.2.cmp(&b.2))
    });
    Ok(items)
}

/// HTML-escapes a string for safe insertion into HTML attributes/text.
fn escape_html(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}

/// Generates a self-contained HTML gallery page from the collected screenshots.
fn generate_gallery_html(items: &[(String, ScreenshotType, PathBuf)]) -> String {
    let mut html = String::new();

    html.push_str("<!DOCTYPE html>\n");
    html.push_str("<html lang=\"en\">\n<head>\n");
    html.push_str("  <meta charset=\"UTF-8\">\n");
    html.push_str("  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">\n");
    html.push_str("  <title>Screenshot Gallery — Steam Game Organizer</title>\n");
    html.push_str("  <style>\n");
    html.push_str("    body { font-family: Segoe UI, Tahoma, Geneva, Verdana, sans-serif; background: #0b0b0f; color: #e8e8ea; margin: 0; padding: 24px; }\n");
    html.push_str("    h1 { font-size: 24px; margin-bottom: 8px; letter-spacing: -0.5px; }\n");
    html.push_str("    .subtitle { color: #8a8a96; font-size: 13px; margin-bottom: 24px; }\n");
    html.push_str("    nav a { color: #58a6ff; text-decoration: none; margin-right: 20px; font-weight: 600; }\n");
    html.push_str("    nav a:hover { text-decoration: underline; }\n");
    html.push_str("    .view-group { margin-bottom: 40px; border: 1px solid #2a2a33; border-radius: 8px; padding: 16px; background: #111116; }\n");
    html.push_str("    .view-title { font-size: 18px; margin: 0 0 16px 0; color: #f1f1f5; border-bottom: 1px solid #2a2a33; padding-bottom: 8px; }\n");
    html.push_str("    .type-group { margin-bottom: 24px; }\n");
    html.push_str("    .type-title { font-size: 14px; color: #8a8a96; margin: 0 0 8px 0; text-transform: uppercase; letter-spacing: 0.5px; }\n");
    html.push_str("    .thumb-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; }\n");
    html.push_str("    .thumb-card { border: 1px solid #2a2a33; border-radius: 6px; padding: 8px; background: #0a0a0e; display: flex; flex-direction: column; align-items: center; }\n");
    html.push_str("    .thumb-card img { max-width: 200px; max-height: 150px; display: block; margin-bottom: 8px; border-radius: 4px; cursor: pointer; }\n");
    html.push_str("    .thumb-card img:hover { border-color: #58a6ff; }\n");
    html.push_str("    .thumb-name { font-size: 11px; color: #8a8a96; text-align: center; word-break: break-all; line-height: 1.3; }\n");
    html.push_str("    .empty { color: #5a5a62; font-style: italic; padding: 24px; }\n");
    html.push_str("    .count { font-size: 12px; color: #58a6ff; margin-left: 8px; }\n");
    html.push_str("  </style>\n");
    html.push_str("</head>\n<body>\n");
    html.push_str("  <h1>Screenshot Gallery</h1>\n");
    html.push_str("  <div class=\"subtitle\">Steam Game Organizer — browse captured UI screenshots</div>\n");

    // Group items by view name, preserving a stable view order.
    let view_order = ["Scan", "Review", "Organize", "Artwork", "Done", "Setup"];
    let mut by_view: Vec<(String, Vec<(String, ScreenshotType, PathBuf)>)> = Vec::new();
    for view in &view_order {
        let view_items: Vec<(String, ScreenshotType, PathBuf)> =
            items.iter().filter(|(v, _, _)| v == view).cloned().collect();
        if !view_items.is_empty() {
            by_view.push((view.to_string(), view_items));
        }
    }

    if by_view.is_empty() {
        html.push_str("  <div class=\"empty\">No screenshots found. Run `--capture-all` or `--view <name>` to capture screenshots first.</div>\n");
    } else {
        for (view, view_items) in &by_view {
            html.push_str(&format!("  <div class=\"view-group\" id=\"{}\">\n", escape_html(view)));
            html.push_str(&format!(
                "    <h2 class=\"view-title\">{}</h2>\n",
                escape_html(view)
            ));

            // Group by screenshot type within the view.
            let mut by_type: Vec<(ScreenshotType, Vec<(String, ScreenshotType, PathBuf)>)> = Vec::new();
            for st in [
                ScreenshotType::FullUI,
                ScreenshotType::Composite,
                ScreenshotType::SideBySide,
                ScreenshotType::Grid,
                ScreenshotType::Region,
                ScreenshotType::Other,
            ] {
                let type_items: Vec<(String, ScreenshotType, PathBuf)> =
                    view_items.iter().filter(|(_, t, _)| *t == st).cloned().collect();
                if !type_items.is_empty() {
                    by_type.push((st, type_items));
                }
            }

            for (stype, type_items) in &by_type {
                html.push_str("    <div class=\"type-group\">\n");
                html.push_str(&format!(
                    "      <h3 class=\"type-title\">{}</h3>\n",
                    stype
                ));
                html.push_str("      <div class=\"thumb-grid\">\n");
                for (_view, _stype2, path) in type_items.iter() {
                    let name = path.file_name().unwrap_or_default().to_string_lossy();
                    // Use a path relative to the HTML output so thumbnails resolve.
                    let rel = path.to_string_lossy().replace('\\', "/");
                    html.push_str("        <div class=\"thumb-card\">\n");
                    html.push_str(&format!(
                        "          <a href=\"{}\" target=\"_blank\"><img src=\"{}\" alt=\"{}\"></a>\n",
                        escape_html(&rel),
                        escape_html(&rel),
                        escape_html(&name)
                    ));
                    html.push_str(&format!(
                        "          <div class=\"thumb-name\">{}</div>\n",
                        escape_html(&name)
                    ));
                    html.push_str("        </div>\n");
                }
                html.push_str("      </div>\n");
                html.push_str("    </div>\n");
            }

            html.push_str("  </div>\n");
        }
    }

    html.push_str("</body>\n</html>\n");
    html
}

/// Generate the screenshot gallery HTML page at `output_html` from screenshots
/// rooted at `screenshots_root`. Optionally opens the page in the default
/// browser when `open_browser` is true.
pub fn generate_gallery(
    screenshots_root: &Path,
    output_html: &Path,
    open_browser: bool,
) -> Result<(), String> {
    let items = collect_screenshots(screenshots_root)?;
    let html = generate_gallery_html(&items);

    if let Some(parent) = output_html.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("Failed to create gallery output dir: {}", e))?;
    }
    std::fs::write(output_html, &html)
        .map_err(|e| format!("Failed to write gallery HTML: {}", e))?;

    eprintln!(
        "[SCREENSHOT_GALLERY] Wrote {} screenshots to {}",
        items.len(),
        output_html.display()
    );

    if open_browser {
        let abs = output_html
            .canonicalize()
            .unwrap_or_else(|_| output_html.to_path_buf());
        let _ = Command::new("rundll32.exe")
            .args(["url.dll,FileProtocolHandler", abs.to_string_lossy().as_ref()])
            .spawn();
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_classify_full_ui() {
        let root = Path::new("docs/screenshots");
        let path = Path::new("docs/screenshots/Scan/Scan - Full UI - COPYFROMSCREEN.png");
        let (view, stype) = classify_screenshot(path, root).unwrap();
        assert_eq!(view, "Scan");
        assert_eq!(stype, ScreenshotType::FullUI);
    }

    #[test]
    fn test_classify_composite() {
        let root = Path::new("docs/screenshots");
        let path = Path::new("docs/screenshots/Organize/Organize - 4x4 Composite - COMPOSITE.png");
        let (view, stype) = classify_screenshot(path, root).unwrap();
        assert_eq!(view, "Organize");
        assert_eq!(stype, ScreenshotType::Composite);
    }

    #[test]
    fn test_classify_grid() {
        let root = Path::new("docs/screenshots");
        let path =
            Path::new("docs/screenshots/Organize/grids/Organize - Quad - R1C1-Top-Left.png");
        let (view, stype) = classify_screenshot(path, root).unwrap();
        assert_eq!(view, "Organize");
        assert_eq!(stype, ScreenshotType::Grid);
    }

    #[test]
    fn test_classify_region() {
        let root = Path::new("docs/screenshots");
        let path =
            Path::new("docs/screenshots/Review/regions/Review - Region - R2C3-r2c3.png");
        let (view, stype) = classify_screenshot(path, root).unwrap();
        assert_eq!(view, "Review");
        assert_eq!(stype, ScreenshotType::Region);
    }

    #[test]
    fn test_classify_side_by_side() {
        let root = Path::new("docs/screenshots");
        let path =
            Path::new("docs/screenshots/Organize/Organize - Full vs Composite - SIDE-BY-SIDE.png");
        let (view, stype) = classify_screenshot(path, root).unwrap();
        assert_eq!(view, "Organize");
        assert_eq!(stype, ScreenshotType::SideBySide);
    }

    #[test]
    fn test_escape_html() {
        assert_eq!(escape_html("<script>alert('x')</script>"), "&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;");
    }

    #[test]
    fn test_collect_empty_dir() {
        let items = collect_screenshots(Path::new("docs/screenshots_nonexistent")).unwrap();
        assert!(items.is_empty());
    }
}
