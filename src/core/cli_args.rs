//! Shared CLI argument definitions used by both `src/bin.rs` (GUI binary entry)
//! and `src/entry.rs` (headless CLI entry). Defining `Args` in one place
//! prevents the two entry points from diverging as new flags are added.

use clap::Parser;
use std::path::PathBuf;

/// CLI arguments for the Steam Game Organizer application.
///
/// Used by both the GUI binary (`src/bin.rs`) and the headless entry point
/// (`src/entry.rs`). Every flag must be handled in both entry points or the
/// behavior will differ between GUI and CLI invocation.
#[derive(Parser, Debug)]
#[command(author, version, about = "Steam Game Organizer", long_about = None)]
pub struct Args {
    /// Run deterministic mock data; no real library changes
    #[arg(long)]
    pub mock: bool,

    /// Run sandbox mode: simulate UI interactions end-to-end, read logs, report issues
    #[arg(long)]
    pub sandbox: bool,

    /// Run the full quality gate: check, clippy, test, build, dependency audit
    #[arg(long)]
    pub quality_gate: bool,

    /// Run dependency audit: check for outdated crates and security vulnerabilities
    #[arg(long)]
    pub dependency_audit: bool,

    /// Build a Windows installer using Inno Setup
    #[arg(long)]
    pub build_installer: bool,

    /// Check SteamCMD availability and Steam installation status
    #[arg(long)]
    pub steamcmd_check: bool,

    /// Scan library for duplicate archives by normalized name + file size
    #[arg(long)]
    pub duplicate_detector: Option<String>,

    /// Scan library for health issues (unidentified, orphaned, oversized)
    #[arg(long)]
    pub library_health_scan: Option<String>,

    /// Scan archives for encryption/password protection
    #[arg(long)]
    pub archive_encryption_scan: Option<String>,

    /// Analyze Steam match confidence distribution across archives
    #[arg(long)]
    pub steam_match_confidence: Option<String>,

    /// Scan for interrupted operations and clean up temp/journal/lock files
    #[arg(long)]
    pub crash_recovery: Option<String>,

    /// Run full system diagnostics: dependency audit, library health,
    /// Steam match confidence, archive encryption, duplicates, crash recovery,
    /// SteamCMD, and installer build readiness
    #[arg(long)]
    pub system_diagnostics: bool,

    /// Verify UI buttons are visible via OCR: launch app, capture all views,
    /// run Tesseract OCR on each screenshot, confirm expected button text appears
    #[arg(long)]
    pub verify_ui: bool,

    /// Print diagnostics report and exit
    #[arg(long)]
    pub diagnostics: bool,

    /// Print health text and exit
    #[arg(long)]
    pub health: bool,

    /// Print version and exit
    #[arg(short, long)]
    pub version: bool,

    /// Handle a steamgameorganizer:// link. Empty means launch the GUI.
    #[arg(long, num_args = 0..=1)]
    pub uri: Option<String>,

    /// Extract an archive to the extract folder, then exit
    #[arg(long)]
    pub extract: Option<String>,

    /// Open the setup wizard, then exit
    #[arg(long)]
    pub setup: bool,

    /// Destination folder for --extract (default: the extract folder)
    #[arg(long)]
    pub dest: Option<String>,

    /// Password for an encrypted .zip or .rar
    #[arg(long, default_value = "")]
    pub zip_password: String,

    /// Launch a single UI view in isolation (scan, review, organize, artwork, done, setup) for testing/screenshots
    #[arg(long)]
    pub view: Option<String>,

    /// Library root directory for mock mode (overrides config)
    #[arg(long)]
    pub library_root: Option<String>,

    /// Mock scenario: empty, populated, error, loading
    #[arg(long, default_value = "populated")]
    pub scenario: String,

    /// Validate settings.json schema and report unknown keys / bad types
    #[arg(long)]
    pub config_validate: bool,

    /// View application log files under logs/ directory
    #[arg(long)]
    pub view_logs: Option<String>,

    /// Batch capture all UI views: capture screenshots for all 6 views sequentially
    #[arg(long)]
    pub capture_all: bool,

    /// Run UI layout analysis on all screenshot PNGs under <dir>
    /// Detects off-screen elements, dead zones, misaligned edges, and other layout issues
    #[arg(long)]
    pub ui_layout_check: Option<String>,

    /// List pending UI issues from the issue tracker
    #[arg(long)]
    pub ui_issue_list: bool,

    /// Mark a UI issue as completed (e.g. --ui-issue-done ISSUE-0001)
    #[arg(long)]
    pub ui_issue_done: Option<String>,

    /// Mark a UI issue as in-progress (e.g. --ui-issue-progress ISSUE-0001)
    #[arg(long)]
    pub ui_issue_progress: Option<String>,

    /// Generate a UI issue report in markdown or HTML format (e.g. --ui-issue-report report.md)
    #[arg(long)]
    pub ui_issue_report: Option<String>,

    /// Issue tracker directory (default: docs/screenshots/live-captures/ui_issues/)
    #[arg(long, default_value = "docs/screenshots/live-captures/ui_issues")]
    pub ui_issue_dir: String,

    /// Generate an HTML gallery page to browse all captured screenshots
    #[arg(long)]
    pub screenshot_gallery: Option<String>,

    /// Optimize all PNG screenshots under <dir> with oxipng for smaller repo size
    #[arg(long)]
    pub optimize_pngs: Option<String>,

    /// Diff two screenshot PNGs side-by-side with pixel difference heatmap.
    /// Generates an HTML report highlighting what changed between captures.
    #[arg(long)]
    pub screenshot_diff: Option<String>,

    /// Convert a captured UI screenshot PNG to color braille text for terminal review.
    /// Use --width to control output width, --grid for layout numbers, --heatmap for
    /// element-density heatmap, --ascii for simple ASCII instead of braille.
    #[arg(long)]
    pub screenshot_to_text: Option<String>,

    /// Output width in characters for --screenshot-to-text (default: 100).
    #[arg(long, default_value = "100")]
    pub screenshot_width: u32,

    /// Draw row/column layout grid above the text render.
    #[arg(long)]
    pub screenshot_grid: bool,

    /// Draw element-density heatmap beneath the text render.
    #[arg(long)]
    pub screenshot_heatmap: bool,

    /// Use simple grayscale ASCII instead of braille cells.
    #[arg(long)]
    pub screenshot_ascii: bool,

    /// Invert brightness (useful for dark UI on dark terminal).
    #[arg(long)]
    pub screenshot_invert: bool,

    /// Disable ANSI color output.
    #[arg(long)]
    pub screenshot_no_color: bool,

    /// Write text render to file instead of stdout.
    #[arg(long)]
    pub screenshot_out: Option<String>,

    /// Disable image dimension/scale stats header.
    #[arg(long)]
    pub screenshot_no_stats: bool,

    // 2026-11-30: Added screenshot-to-text and screenshot-to-ascii-art CLI flags for UI design review support
}

/// Resolve the project root by searching upward from the exe directory for Cargo.toml.
///
/// Shared by both `src/bin.rs` (GUI entry) and `src/entry.rs` (headless CLI entry)
/// so the two entry points cannot diverge in how they locate the project root.
pub fn resolve_project_root() -> PathBuf {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| std::env::current_dir().unwrap_or_default());

    eprintln!("[DEBUG] resolve_project_root: exe_dir={:?}", exe_dir);

    let mut root = exe_dir.clone();
    for candidate in exe_dir.ancestors() {
        let has_cargo = candidate.join("Cargo.toml").is_file();
        eprintln!("[DEBUG]   checking {}: Cargo.toml={}", candidate.display(), has_cargo);
        if has_cargo {
            root = candidate.to_path_buf();
            break;
        }
    }

    eprintln!("[DEBUG] resolve_project_root: root={:?}", root);

    // Refuse to resolve to a drive root (e.g. `C:\`). A path like `C:\foo` is
    // NOT a drive root — only exactly `X:\` (3 chars) qualifies.
    let root_str = root.to_string_lossy().to_string();
    let is_drive_root = root_str.len() == 3
        && root_str.as_bytes()[1] == b':'
        && root_str.as_bytes()[2] == b'\\';
    if is_drive_root {
        return exe_dir
            .parent()
            .unwrap_or(&std::env::current_dir().unwrap_or_default())
            .to_path_buf();
    }

    root
}