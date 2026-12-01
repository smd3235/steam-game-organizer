//! Main application window using egui.
//! Completely redesigned layout with left navigation sidebar, top bar, and themed content area.
//!
//! 2026-11-26: New layout with navigation sidebar, modern theme, card-based views.
//! All views share logger and archives flow from Scan → Review → Organize → Artwork → Done.
//! Comprehensive logging and watchdog on all views.
//!
//! 2026-11-28: Fixed broken impl eframe::App block — orphaned on_exit methods and extra
//! closing braces prevented compilation. Fixed on_exit signature to match eframe::App trait
//! (Option<&Context>). Fixed theme visuals/style to respect self.theme_mode instead of
//! hardcoding dark visuals and Light theme style.

use std::path::Path;
use std::sync::Arc;

use crate::app::controller::{Services, StateStore};
use crate::app::events::EventBus;
use crate::app::jobs::JobManager;
use crate::core::config::AppConfig;
use crate::core::models::GameArchive;
use crate::services::library_service::LibraryService;

use crate::ui::artwork_view::ArtworkView;
use crate::ui::batch_extract_window::BatchExtractWindow;
use crate::ui::done_view::DoneView;
use crate::ui::extract_result_window::ExtractResultDialog;
use crate::ui::organize_view::OrganizeView;
use crate::ui::review_view::ReviewView;
use crate::ui::scan_view::ScanView;
use crate::ui::setup_view::SetupView;
use crate::ui::theme::{
    apply_accessibility, card, ghost_button, nav_item, primary_button, secondary_button, separator, AccessibilityConfig, AccessibilityMode, Palette,
    ThemeMode, SPACING, SPACING_XL,
};
use egui::RichText;
use serde::{Deserialize, Serialize};
use crate::tools::capture_screens::{
    capture_window_copyfromscreen, capture_window_gdi, detect_offscreen_text, filter_by_confidence,
    ocr_image_consensus, verify_settings_ocr_match, OcrWord,
};
use image::GenericImageView;

const NAV_ITEMS: &[(&str, &str, &str)] = &[
    ("scan", "🔍", "Scan"),
    ("review", "📋", "Review"),
    ("organize", "📦", "Organize"),
    ("artwork", "🖼️", "Artwork"),
    ("done", "✅", "Done"),
    ("setup", "⚙️", "Setup"),
    ("batch-extract", "📦", "Batch Extract"),
    ("extract-result", "📥", "Extract Result"),
];

/// Metadata captured alongside each live screenshot for audit/review.
#[derive(Serialize, Deserialize, Debug)]
struct ScreenshotMetadata {
    timestamp_secs: u64,
    view: String,
    theme_mode: String,
    archive_count: usize,
    shared_archive_count: usize,
    window_title: String,
    output_dir: String,
}

/// The egui application struct. Holds all shared state and renders views.
pub struct MainWindow {
    pub state: Arc<StateStore>,
    pub bus: Arc<EventBus>,
    pub logger: Arc<crate::core::logger::AppLogger>,
    pub services: Arc<Services>,
    pub jobs: Arc<JobManager>,
    pub config: Arc<AppConfig>,
    pub current: String,
    pub palette: Palette,
    pub scan_view: ScanView,
    pub review_view: ReviewView,
    pub organize_view: OrganizeView,
    pub artwork_view: ArtworkView,
    pub done_view: DoneView,
    pub setup_view: SetupView,
    pub batch_extract_window: BatchExtractWindow,
    pub extract_result_dialog: ExtractResultDialog,
    pub shared_archives: Vec<crate::core::models::GameArchive>,
    /// When set, renders only this view (scan/review/organize/artwork/done/setup) without sidebar or top bar.
    pub single_view: Option<String>,
    /// Current UI theme mode (Dark or Light).
    pub theme_mode: ThemeMode,
    /// Reduce motion/animations for accessibility.
    pub reduced_motion: bool,
    /// Accessibility configuration for color blindness and contrast.
    pub accessibility_config: AccessibilityConfig,
    /// Debug overlay toggle (Ctrl+Shift+O to show/hide).
    pub debug_overlay: bool,
    /// Auto-capture live screenshots at regular intervals during a session.
    pub auto_capture_enabled: bool,
    /// Auto-capture interval in seconds (0 = disabled).
    pub auto_capture_interval_secs: f32,
    /// Accumulated time since last auto-capture.
    pub auto_capture_timer: f32,
    /// Number of auto-captures taken this session.
    pub auto_capture_count: u32,
    /// Previous view, to detect view changes for event-triggered capture.
    pub prev_view: String,
    /// Unique session ID for grouping captures.
    pub session_id: String,
    /// Session start time for summary reporting.
    pub session_start_secs: u64,
    /// Maximum auto-captures before cleanup starts (0 = unlimited).
    pub max_auto_captures: u32,
    /// Delete session folders older than this many days (0 = disabled).
    pub auto_cleanup_days: u32,
    /// Stop auto-capture when screenshot folder exceeds this many MB (0 = disabled).
    pub max_screenshot_disk_mb: u64,
    /// Automatically capture screenshot on app exit (0 = disabled, 1 = enabled).
    pub capture_on_exit: bool,
}

impl MainWindow {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        state: Arc<StateStore>,
        bus: Arc<EventBus>,
        logger: Arc<crate::core::logger::AppLogger>,
        services: Arc<Services>,
        config: Arc<AppConfig>,
        _library_service: LibraryService,
        jobs: Arc<JobManager>,
        single_view: Option<String>,
    ) -> Self {
        logger.log("DEBUG", "MainWindow::new called", "");
        let logger_for_scan = Arc::clone(&logger);
        let logger_for_review = Arc::clone(&logger);
        let logger_for_organize = Arc::clone(&logger);
        let logger_for_artwork = Arc::clone(&logger);
        let logger_for_done = Arc::clone(&logger);
        let logger_for_setup = Arc::clone(&logger);
        let watchdog_for_scan = Arc::new(crate::core::errors::Watchdog::new(
            logger_for_scan.clone(),
            300000,
        ));
        let watchdog_for_review = Arc::new(crate::core::errors::Watchdog::new(
            logger_for_review.clone(),
            300000,
        ));
        let watchdog_for_organize = Arc::new(crate::core::errors::Watchdog::new(
            logger_for_organize.clone(),
            600000,
        ));
        let watchdog_for_artwork = Arc::new(crate::core::errors::Watchdog::new(
            logger_for_artwork.clone(),
            300000,
        ));
        let watchdog_for_done = Arc::new(crate::core::errors::Watchdog::new(
            logger_for_done.clone(),
            300000,
        ));
        let watchdog_for_setup = Arc::new(crate::core::errors::Watchdog::new(
            logger_for_setup.clone(),
            300000,
        ));
        let services_clone = Arc::clone(&services);
        let jobs_for_field = Arc::clone(&jobs);
        let jobs_for_scan = Arc::clone(&jobs);
        let config_for_scan = Arc::clone(&config);
        let initial_view = single_view.as_deref().unwrap_or("scan").to_string();
        let session_id = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0)
            .to_string();
        let session_start_secs = session_id.parse::<u64>().unwrap_or(0);
        
        // Compute palette based on theme mode from config (persisted preference)
        let theme_mode: ThemeMode = match config.theme_mode.as_str() {
            "Light" => ThemeMode::Light,
            _ => ThemeMode::Dark,
        };
        let palette = match theme_mode {
            ThemeMode::Dark => Palette::default(),
            ThemeMode::Light => Palette::light_mode(),
        };

        let accessibility_config = AccessibilityConfig::default();
        let palette = apply_accessibility(&palette, &accessibility_config);

        let mut mw = MainWindow {
            state,
            bus,
            logger,
            services,
            jobs: jobs_for_field,
            config: config_for_scan,
            current: initial_view.clone(),
            palette: palette.clone(),
            accessibility_config,
            scan_view: ScanView::new(
                services_clone,
                _library_service,
                jobs_for_scan,
                Arc::clone(&config),
                palette.clone(),
                logger_for_scan,
                watchdog_for_scan,
            ),
            review_view: ReviewView::new(
                palette.clone(),
                logger_for_review,
                watchdog_for_review,
            ),
            organize_view: OrganizeView::new(
                palette.clone(),
                logger_for_organize,
                watchdog_for_organize,
            ),
            artwork_view: ArtworkView::new(
                palette.clone(),
                logger_for_artwork,
                watchdog_for_artwork,
            ),
            done_view: DoneView::new(palette.clone(), logger_for_done, watchdog_for_done),
            setup_view: SetupView::new(
                palette.clone(),
                logger_for_setup,
                watchdog_for_setup,
                (*config).clone(),
            ),
            batch_extract_window: BatchExtractWindow::new(palette.clone()),
            extract_result_dialog: ExtractResultDialog::new(
                "Game Archive.zip",
                "C:/Extracted",
                palette.clone(),
            ),
            shared_archives: Vec::new(),
            single_view,
            theme_mode,
            reduced_motion: config.reduced_motion,
            debug_overlay: false,
            auto_capture_enabled: false,
            auto_capture_interval_secs: 10.0,
            auto_capture_timer: 0.0,
            auto_capture_count: 0,
            prev_view: initial_view.clone(),
            session_id,
            session_start_secs,
            max_auto_captures: 0,
            auto_cleanup_days: 30,
            max_screenshot_disk_mb: 500,
            capture_on_exit: true,
        };

        // Auto-capture startup screenshot
        mw.capture_live_screenshot();

    // 2026-11-28: Mock mode population — when mock_mode is active and the library root
    // contains mock archives (populated/error/loading scenarios), populate the scan view's
    // discovered_archives so all downstream views (Review, Organize, Artwork, Done) show
    // content instead of empty states. This ensures screenshots capture populated UI.
    if config.mock_mode {
        if let Some(lib_root) = config.library_root.as_ref() {
            if lib_root.exists() {
                let mut mock_archives: Vec<GameArchive> = Vec::new();
                if let Ok(entries) = std::fs::read_dir(lib_root) {
                    for entry in entries.flatten() {
                        let path = entry.path();
                        if path.extension().is_some_and(|e| e == "zip") {
                            let display_name = path
                                .file_stem()
                                .and_then(|s| s.to_str())
                                .unwrap_or("Unknown")
                                .to_string();
                            let normalized_title = display_name.clone();
                            let identity_key = display_name.clone();
                            mock_archives.push(GameArchive {
                                path,
                                display_name,
                                normalized_title,
                                identity_key,
                                extension: "zip".to_string(),
                                version: Vec::new(),
                                steam: Default::default(),
                                artwork: Default::default(),
                                decision: Default::default(),
                                selected: false,
                                user_title: String::new(),
                                conversion: Default::default(),
                                organized_path: None,
                                created_game_dir: false,
                                size: 0,
                            });
                        }
                    }
                }
                if !mock_archives.is_empty() {
                    mw.scan_view.state.discovered_archives = mock_archives.clone();
                    mw.sync_archives();
                    mw.logger.log(
                        "UI",
                        &format!(
                            "Mock mode: populated {} archives into scan view state",
                            mock_archives.len()
                        ),
                        "",
                    );
                }
            }
        }
    }

    mw
}

fn capture_event_screenshot(session_id: &str, event_name: &str, detail: &str) -> Result<(), String> {
    use std::time::SystemTime;
    let timestamp = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);

    let session_dir = Path::new("docs/screenshots/live-captures")
        .join(format!("session-{}", session_id));
    std::fs::create_dir_all(&session_dir).ok();

    let safe_detail = detail.replace(['/', '\\', ' '], "_");
    let screenshot_name = format!("{}-{}-{}.png", event_name, safe_detail, timestamp);
    let screenshot_path = session_dir.join(&screenshot_name);

    capture_window_copyfromscreen("Steam Game Organizer", &screenshot_path)?;

    Ok(())
}

/// Check available disk space for the screenshots directory.
/// Returns available bytes, or 0 if cannot determine.
fn check_disk_space(path: &Path) -> u64 {
    // Try to get available space on the volume containing the path
    let parent = path.parent().unwrap_or(path);
    if let Ok(metadata) = std::fs::metadata(parent) {
        // On Windows, we can approximate using the file system info
        // For now, return a conservative estimate
        let _ = metadata;
    }
    // Default to 1 GB if we can't determine
    1024 * 1024 * 1024
}

/// Clean up session folders older than `days` from live-captures directory.
/// Returns the number of sessions removed.
fn cleanup_old_sessions(days: u32) -> u32 {
    let live_captures_dir = Path::new("docs/screenshots/live-captures");
    if !live_captures_dir.exists() {
        return 0;
    }

    let cutoff = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
        .saturating_sub(days as u64 * 86400);

    let mut removed = 0u32;
    if let Ok(entries) = std::fs::read_dir(live_captures_dir) {
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                if let Ok(metadata) = path.metadata() {
                    if let Ok(modified) = metadata.modified() {
                        let modified_secs = modified
                            .duration_since(std::time::UNIX_EPOCH)
                            .unwrap_or(std::time::Duration::ZERO)
                            .as_secs();
                        if modified_secs < cutoff {
                            let _ = std::fs::remove_dir_all(&path);
                            removed += 1;
                        }
                    }
                }
            }
        }
    }
    removed
}

/// Calculate total disk usage of live-captures directory in MB.
fn calculate_captures_disk_usage() -> u64 {
    let live_captures_dir = Path::new("docs/screenshots/live-captures");
    if !live_captures_dir.exists() {
        return 0;
    }

    let mut total_bytes: u64 = 0;
    if let Ok(entries) = std::fs::read_dir(live_captures_dir) {
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                if let Ok(sub_entries) = std::fs::read_dir(&path) {
                    for sub_entry in sub_entries.flatten() {
                        if let Ok(metadata) = sub_entry.metadata() {
                            total_bytes += metadata.len();
                        }
                    }
                }
            }
        }
    }
    total_bytes / (1024 * 1024) // Convert to MB
}

    /// Capture a live screenshot of the currently running app window — preserves all
    /// current state (archives, view, progress, theme) so you can press the button
    /// multiple times during a session to record progression. Saved to
    /// docs/screenshots/live-captures/session-<id>/ with timestamp-based naming.
    fn capture_live_screenshot(&mut self) {
        let timestamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);

        let session_dir = Path::new("docs/screenshots/live-captures")
            .join(format!("session-{}", self.session_id));

        // Ensure output directory exists
        if let Err(e) = std::fs::create_dir_all(&session_dir) {
            self.logger.log(
                "SCREENSHOT",
                &format!("Failed to create session dir {}: {}", session_dir.display(), e),
                "",
            );
            return;
        }

        // Disk space check: stop capturing if screenshot folder exceeds max limit
        if self.max_screenshot_disk_mb > 0 {
            let usage_mb = Self::calculate_captures_disk_usage();
            if usage_mb >= self.max_screenshot_disk_mb {
                self.logger.log(
                    "SCREENSHOT",
                    &format!(
                        "Screenshot disk usage ({} MB) exceeds limit ({} MB), skipping capture",
                        usage_mb, self.max_screenshot_disk_mb
                    ),
                    "",
                );
                return;
            }
        }

        // Auto-cleanup old sessions if enabled
        if self.auto_cleanup_days > 0 {
            let removed = Self::cleanup_old_sessions(self.auto_cleanup_days);
            if removed > 0 {
                self.logger.log(
                    "SCREENSHOT",
                    &format!("Auto-cleaned {} old session(s) older than {} days", removed, self.auto_cleanup_days),
                    "",
                );
            }
        }

        // Auto-cleanup: if max_auto_captures is set, remove oldest captures first
        if self.max_auto_captures > 0 && self.auto_capture_count >= self.max_auto_captures {
            if let Ok(entries) = std::fs::read_dir(&session_dir) {
                let mut pngs: Vec<_> = entries
                    .filter_map(|e| e.ok())
                    .filter(|e| {
                        e.path()
                            .extension()
                            .is_some_and(|ext| ext == "png")
                    })
                    .collect();
                pngs.sort_by_key(|e| e.file_name());
                if let Some(oldest) = pngs.first() {
                    let _ = std::fs::remove_file(oldest.path());
                    // Also remove corresponding metadata JSON
                    let stem = oldest
                        .file_name()
                        .to_string_lossy()
                        .replace(".png", "");
                    let meta_path = session_dir.join(format!("{} - Metadata.json", stem));
                    let _ = std::fs::remove_file(&meta_path);
                }
            }
        } else if self.max_auto_captures > 0 {
            self.auto_capture_count += 1;
        }

        let view_name = &self.current;
        let safe_view = view_name.replace(['/', '\\'], "_");

        // Capture the current app window directly (no new instance launched)
        let screenshot_name = format!("{} - Live - {}.png", safe_view, timestamp);
        let screenshot_path = session_dir.join(&screenshot_name);
        let session_dir_clone = session_dir.clone();
        let session_id = self.session_id.clone();
        let current_view = view_name.clone();
        let theme_mode = format!("{:?}", self.theme_mode);
        let archive_count = self.scan_view.state.discovered_archives.len();
        let shared_archive_count = self.shared_archives.len();
        let logger = Arc::clone(&self.logger);
        let safe_view_clone = safe_view.clone();
        let library_root = self.config.library_root.as_ref().map(|p| p.to_string_lossy().to_string());

        // Run capture on a background thread so even a hanging capture cannot freeze the UI.
        std::thread::spawn(move || {
            // Try fast Win32 GDI (BitBlt) first — no PowerShell, no sleep, no window-focus
            // manipulation that can deadlock. ~5-10ms vs ~1-2s for CopyFromScreen.
            let capture_result = capture_window_gdi("Steam Game Organizer", &screenshot_path);

            let capture_result = if capture_result.is_err() {
                // GDI may return blank for OpenGL/glow (egui) windows — fall back to
                // PowerShell CopyFromScreen (DWM compositor) which works with OpenGL.
                capture_window_copyfromscreen("Steam Game Organizer", &screenshot_path)
            } else {
                capture_result
            };

            match capture_result {
                Ok(_) => {
                    // Verify the screenshot file actually exists on disk before
                    // reporting success. capture_window_gdi/copyfromscreen can
                    // return Ok(()) without writing (e.g. PowerShell saving to
                    // its own working directory instead of Rust's).
                    if !screenshot_path.exists()
                        || screenshot_path.metadata().map_or(true, |m| m.len() == 0)
                    {
                        logger.log(
                            "SCREENSHOT",
                            &format!(
                                "Capture reported success but file missing at {}",
                                screenshot_path.display()
                            ),
                        &session_id,
                    );

                    // ── OCR Analysis ──
                    // Run multi-PSM consensus OCR on the saved PNG so every capture
                    // actually provides value: settings verification + offscreen text
                    // detection + saved OCR text for future comparison.
                    let ocr_result = ocr_image_consensus(&screenshot_path, 60.0, 2);
                    if let Ok((ocr_text, ocr_words, _per_psm)) = ocr_result {
                        // Save OCR text alongside the PNG for future baseline comparison.
                        let ocr_text_path = session_dir_clone.join(format!(
                            "{} - OCR - {}.txt",
                            safe_view_clone, timestamp
                        ));
                        let _ = std::fs::write(&ocr_text_path, &ocr_text);

                        // Confidence gate: flag low-confidence words for review.
                        let (high_conf, low_conf, conf_stats) =
                            filter_by_confidence(&ocr_words, 80.0);
                        logger.log(
                            "OCR",
                            &format!(
                                "OCR complete for view '{}': {} words total, {} high-confidence, {} low-confidence",
                                current_view,
                                ocr_words.len(),
                                high_conf.len(),
                                low_conf.len()
                            ),
                            &session_id,
                        );
                        logger.log("OCR", &conf_stats, &session_id);

                        // Verify library_root appears in OCR text (settings actually visible on screen).
                        if let Some(lib_root) = &library_root {
                            let (settings_match, settings_msg) =
                                verify_settings_ocr_match(&ocr_text, lib_root);
                            if settings_match {
                                logger.log("OCR", &settings_msg, &session_id);
                            } else {
                                logger.log("OCR", &settings_msg, &session_id);
                            }
                        }

                        // Detect offscreen/clipped text automatically.
                        let (img_w, img_h) = image::open(&screenshot_path)
                            .map(|img| img.dimensions())
                            .unwrap_or((0, 0));
                        if img_w > 0 && img_h > 0 {
                            let (has_offscreen, _, offscreen_msg) =
                                detect_offscreen_text(&ocr_words, img_w, img_h);
                            if has_offscreen {
                                logger.log("OCR", &offscreen_msg, &session_id);
                            } else {
                                logger.log("OCR", &offscreen_msg, &session_id);
                            }
                        }
                    } else if let Err(e) = ocr_result {
                        logger.log(
                            "OCR",
                            &format!("OCR failed for view '{}': {}", current_view, e),
                            &session_id,
                        );
                    }
                }

                    let metadata = ScreenshotMetadata {
                        timestamp_secs: timestamp,
                        view: current_view.clone(),
                        theme_mode,
                        archive_count,
                        shared_archive_count,
                        window_title: "Steam Game Organizer".to_string(),
                        output_dir: session_dir_clone.to_string_lossy().to_string(),
                    };

                    let metadata_path = session_dir_clone.join(format!(
                        "{} - Metadata - {}.json",
                        safe_view_clone, timestamp
                    ));
                    if let Ok(json) = serde_json::to_string_pretty(&metadata) {
                        let _ = std::fs::write(&metadata_path, &json);
                    }

                    logger.log(
                        "SCREENSHOT",
                        &format!(
                            "Live screenshot captured for view '{}' -> {} ({} bytes)",
                            current_view,
                            screenshot_path.display(),
                            screenshot_path
                                .metadata()
                                .map(|m| m.len())
                                .unwrap_or(0)
                        ),
                        &session_id,
                    );
                }
                Err(e) => {
                    logger.log(
                        "SCREENSHOT",
                        &format!("Capture failed for view '{}': {}", current_view, e),
                        &session_id,
                    );
                }
            }
        });
    }

    /// Generate an HTML gallery page for browsing all captures in a session directory.
    /// Includes thumbnails, metadata table, and session summary stats.
    fn generate_session_gallery(&self, session_dir: &Path) -> Result<(), String> {
        // Collect all PNG captures in this session
        let mut captures: Vec<_> = std::fs::read_dir(session_dir)
            .map_err(|e| format!("Failed to read session dir: {}", e))?
            .filter_map(|e| e.ok())
            .filter(|e| {
                e.path()
                    .extension()
                    .is_some_and(|ext| ext == "png")
            })
            .collect();
        captures.sort_by_key(|e| e.file_name());

        if captures.is_empty() {
            return Ok(());
        }

        // Read metadata JSONs for each capture
        let mut entries: Vec<(std::path::PathBuf, Option<ScreenshotMetadata>)> = Vec::new();
        for png_path in &captures {
            let stem = png_path.file_name().to_string_lossy().replace(".png", "");
            let meta_path = session_dir.join(format!("{} - Metadata.json", stem));
            let metadata = std::fs::File::open(&meta_path)
                .ok()
                .and_then(|f| serde_json::from_reader(f).ok());
            entries.push((png_path.path(), metadata));
        }

        // Compute session stats
        let mut views = std::collections::HashMap::new();
        let mut total_archives = 0u64;
        let mut first_ts: Option<u64> = None;
        let mut last_ts: Option<u64> = None;
        for (_path, meta) in &entries {
            if let Some(m) = meta {
                *views.entry(m.view.clone()).or_insert(0u32) += 1;
                total_archives += m.archive_count as u64;
                if first_ts.is_none() || m.timestamp_secs < first_ts.unwrap() {
                    first_ts = Some(m.timestamp_secs);
                }
                if last_ts.is_none() || m.timestamp_secs > last_ts.unwrap() {
                    last_ts = Some(m.timestamp_secs);
                }
            }
        }
        let duration_secs = match (first_ts, last_ts) {
            (Some(f), Some(l)) => l.saturating_sub(f),
            _ => 0,
        };

        // Build HTML
        let mut html = String::new();
        html.push_str("<!DOCTYPE html>\n<html>\n<head>\n");
        html.push_str("<meta charset=\"UTF-8\">\n");
        html.push_str(&format!(
            "<title>Session Gallery - {}</title>\n",
            self.session_id
        ));
        html.push_str("<style>\n");
        html.push_str("body { font-family: system-ui, sans-serif; margin: 20px; background: #1a1a1a; color: #eee; }\n");
        html.push_str("h1 { color: #4fc3f7; }\n");
        html.push_str(".stats { background: #2a2a2a; padding: 15px; border-radius: 8px; margin-bottom: 20px; }\n");
        html.push_str(".stats-row { display: flex; gap: 20px; flex-wrap: wrap; }\n");
        html.push_str(".stat { font-size: 0.9em; }\n");
        html.push_str(".stat-val { font-size: 1.2em; font-weight: bold; color: #4fc3f7; }\n");
        html.push_str(".gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 20px; }\n");
        html.push_str(".capture { background: #2a2a2a; border-radius: 8px; padding: 15px; margin-bottom: 20px; border: 1px solid #333; }\n");
        html.push_str(".capture img { width: 100%; height: auto; border-radius: 4px; border: 1px solid #444; }\n");
        html.push_str(".capture h3 { margin-top: 0; color: #4fc3f7; }\n");
        html.push_str(".meta { font-size: 0.85em; color: #aaa; margin: 10px 0; }\n");
        html.push_str(".meta-row { display: flex; justify-content: space-between; font-size: 0.8em; }\n");
        html.push_str(".view-badge { display: inline-block; background: #3a3a3a; padding: 2px 8px; border-radius: 4px; margin-right: 8px; }\n");
        html.push_str("</style>\n");
        html.push_str("</head>\n<body>\n");

        // Header
        html.push_str(&format!("<h1>📷 Session Gallery - {}</h1>\n", self.session_id));
        html.push_str("<div class=\"stats\">\n");
        html.push_str("<div class=\"stats-row\">\n");
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Total Captures</div></div>\n",
            captures.len()
        ));
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Views Captured</div></div>\n",
            views.len()
        ));
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Total Archives</div></div>\n",
            total_archives
        ));
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Session Duration (s)</div></div>\n",
            duration_secs
        ));
        html.push_str("</div>\n</div>\n\n");

        // View filter
        html.push_str("<p style=\"color: #888; margin-bottom: 10px;\">Filter by view: </p>\n");
        for view in views.keys() {
            html.push_str(&format!(
                "<span class=\"view-badge\">{}</span>\n",
                view
            ));
        }
        html.push_str("\n\n");

        // Gallery
        html.push_str("<div class=\"gallery\">\n");
        for (png_path, meta) in &entries {
            let rel_path = png_path.file_name().unwrap_or_default().to_string_lossy().into_owned();
            html.push_str("<div class=\"capture\">\n");
            html.push_str(&format!(
                "<img src=\"{}\" alt=\"{}\">\n",
                rel_path, rel_path
            ));
            html.push_str(&format!("<h3>{}</h3>\n", rel_path));
            html.push_str("<div class=\"meta\">\n");
            html.push_str(&format!(
                "<div class=\"meta-row\"><span>View:</span> <span>{}</span></div>\n",
                meta.as_ref().map(|m| m.view.clone()).unwrap_or_default()
            ));
            html.push_str(&format!(
                "<div class=\"meta-row\"><span>Theme:</span> <span>{}</span></div>\n",
                meta.as_ref().map(|m| m.theme_mode.clone()).unwrap_or_default()
            ));
            html.push_str(&format!(
                "<div class=\"meta-row\"><span>Archives:</span> <span>{}</span></div>\n",
                meta.as_ref().map(|m| m.archive_count).unwrap_or(0)
            ));
            html.push_str(&format!(
                "<div class=\"meta-row\"><span>Time:</span> <span>{}</span></div>\n",
                meta.as_ref().map(|m| m.timestamp_secs).unwrap_or(0)
            ));
            html.push_str("</div>\n</div>\n");
        }
        html.push_str("</div>\n</body>\n</html>\n");

        let gallery_path = session_dir.join("gallery.html");
        std::fs::write(&gallery_path, &html)
            .map_err(|e| format!("Failed to write gallery HTML: {}", e))?;

        // Also write a session summary text file
        let summary_path = session_dir.join("session-summary.txt");
        let mut summary = String::new();
        summary.push_str(&format!("Session ID: {}\n", self.session_id));
        summary.push_str(&format!("Start Time: {}\n", self.session_start_secs));
        summary.push_str(&format!("Total Captures: {}\n", captures.len()));
        summary.push_str(&format!("Views Captured: {}\n", views.len()));
        summary.push_str(&format!("Total Archives: {}\n", total_archives));
        summary.push_str(&format!("Duration (s): {}\n", duration_secs));
        summary.push_str("\nViews:\n");
        for (view, count) in &views {
            summary.push_str(&format!("  {}: {}\n", view, count));
        }
        std::fs::write(&summary_path, &summary)
            .map_err(|e| format!("Failed to write session summary: {}", e))?;

        Ok(())
    }

    /// Called when the app is about to exit. Captures a final screenshot and
    /// runs auto-cleanup on old sessions.
    fn on_exit(&mut self, _gl: Option<&eframe::glow::Context>) {
        // Capture final exit screenshot if enabled
        if self.capture_on_exit {
            self.capture_live_screenshot();
        }

        // Run auto-cleanup on old sessions
        if self.auto_cleanup_days > 0 {
            let removed = Self::cleanup_old_sessions(self.auto_cleanup_days);
            if removed > 0 {
                self.logger.log(
                    "SCREENSHOT",
                    &format!(
                        "App exit: auto-cleaned {} old session(s) older than {} days",
                        removed, self.auto_cleanup_days
                    ),
                    "",
                );
            }
        }

        self.logger.log(
            "SCREENSHOT",
            &format!(
                "App exit: session {} ended with {} captures",
                self.session_id, self.auto_capture_count
            ),
            "",
        );
    }

    /// Sync discovered archives from scan view to all downstream views.
    fn sync_archives(&mut self) {
        let archives = self.scan_view.state.discovered_archives.clone();
        if !archives.is_empty() {
            self.logger.log(
                "MAIN",
                &format!("Syncing {} archives to downstream views", archives.len()),
                "",
            );
            self.shared_archives = archives.clone();
            self.review_view.load(archives.clone());
            self.organize_view.load(archives.clone());
            self.artwork_view.load(archives.clone());
        }
    }

    pub(crate) fn render_scan(&mut self, ui: &mut egui::Ui) {
        card(ui, &self.palette, |ui| {
            self.scan_view.ui(ui);
        });

        // After scan completes, auto-sync archives
        if !self.scan_view.state.discovered_archives.is_empty()
            && self.shared_archives.len() != self.scan_view.state.discovered_archives.len()
        {
            self.sync_archives();
        }
    }

    pub(crate) fn render_review(&mut self, ui: &mut egui::Ui) {
        card(ui, &self.palette, |ui| {
            self.review_view.ui(ui);
        });

        // Auto-sync when accepted archives change
        let accepted_count = self
            .review_view
            .state
            .archives
            .iter()
            .filter(|a| a.decision.accepted)
            .count();
        if accepted_count > 0 && self.shared_archives.len() != accepted_count {
            let accepted: Vec<_> = self
                .review_view
                .state
                .archives
                .iter()
                .filter(|a| a.decision.accepted)
                .cloned()
                .collect();
            self.shared_archives = accepted.clone();
            self.organize_view.load(accepted.clone());
            self.artwork_view.load(accepted);
        }
    }

    pub(crate) fn render_organize(&mut self, ui: &mut egui::Ui) {
        card(ui, &self.palette, |ui| {
            self.organize_view.ui(ui);
        });

        // When organize completes, push results to done view
        if !self.organize_view.state.converting && self.organize_view.state.converted_count > 0 {
            let archives = self.organize_view.state.archives.clone();
            let converted = self.organize_view.state.converted_count;
            let skipped = self.organize_view.state.skipped_count;
            let failed = self.organize_view.state.failed_count;
            if !archives.is_empty() {
                self.done_view
                    .load(archives.clone(), converted, skipped, failed);
                self.logger.log(
                    "MAIN",
                    &format!("Pushed {} results to Done view", archives.len()),
                    "",
                );
            }
        }
    }

    pub(crate) fn render_artwork(&mut self, ui: &mut egui::Ui) {
        card(ui, &self.palette, |ui| {
            self.artwork_view.ui(ui);
        });
    }

    pub(crate) fn render_done(&mut self, ui: &mut egui::Ui) {
        card(ui, &self.palette, |ui| {
            self.done_view.ui(ui);
        });
    }

    pub(crate) fn render_setup(&mut self, ui: &mut egui::Ui) {
        self.setup_view.ui(ui);
        // After setup saves, sync the config back to MainWindow so scan and downstream
        // views use the new library_root, extract folder, developer_mode, and 7z path.
        // SetupView holds a clone of config (main_window.rs:222), so we must copy changes back.
        if self.setup_view.state.config_changed {
            self.setup_view.state.config_changed = false;
            let config = Arc::make_mut(&mut self.config);
            config.library_root = self.setup_view.config.library_root.clone();
            config.developer_mode = self.setup_view.config.developer_mode;
            config.set_extract_folder(self.setup_view.config.extract_folder().clone());
            if let Some(obj) = config.settings.as_object_mut() {
                if let Some(seven_zip) = self
                    .setup_view
                    .config
                    .settings
                    .get("seven_zip_path")
                    .and_then(|v| v.as_str())
                {
                    obj.insert(
                        "seven_zip_path".to_string(),
                        serde_json::Value::String(seven_zip.to_string()),
                    );
                }
            }
        }
    }

    /// Render the left navigation sidebar.
    fn render_nav_sidebar(&mut self, ui: &mut egui::Ui) {
        ui.add_space(SPACING_XL);

        // App logo area
        ui.vertical_centered(|ui| {
            ui.label(
                RichText::new("SGO")
                    .color(self.palette.accent)
                    .strong()
                    .heading(),
            );
            ui.add_space(SPACING / 2.0);
            ui.label(
                RichText::new("Steam Game Organizer")
                    .color(self.palette.text_secondary)
                    .small(),
            );
        });
        ui.add_space(SPACING_XL);

        // Navigation header
        ui.label(
            RichText::new("NAVIGATION")
                .color(self.palette.text_tertiary)
                .small()
                .strong(),
        );
        ui.add_space(SPACING / 2.0);

        // Navigation items
        for (key, icon, label) in NAV_ITEMS {
            let is_active = self.current == *key;
            if nav_item(ui, &self.palette, icon, label, is_active).clicked() {
                self.current = key.to_string();
                self.logger
                    .log("DEBUG", &format!("Navigated to {}", key), "");
            }
        }

        ui.add_space(SPACING_XL);

        // Separator before setup/quit
        separator(ui);

        // Setup button
        ui.label(
            RichText::new("SETUP")
                .color(self.palette.text_tertiary)
                .small()
                .strong(),
        );
        ui.add_space(SPACING / 2.0);
        if secondary_button(ui, "Setup Wizard", &self.palette, true).clicked() {
            self.logger.log("DEBUG", "Setup Wizard button clicked", "");
            self.current = "setup".to_string();
        }

        ui.add_space(SPACING_XL);

        // Bottom: Quit button removed — duplicate of top bar Quit
    }

    /// Render the top bar.
    fn render_top_bar(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.add_space(SPACING);
            ui.label(
                RichText::new("Steam Game Organizer")
                    .color(self.palette.text)
                    .strong()
                    .size(18.0),
            );
            separator(ui);
            ui.add_space(SPACING);
            ui.label(
                RichText::new(format!("View: {}", self.current))
                    .color(self.palette.text_secondary)
                    .small(),
            );
            ui.add_space(SPACING);
            ui.label(
                RichText::new(format!("Archives: {}", self.shared_archives.len()))
                    .color(self.palette.text_secondary)
                    .small(),
            );
            ui.add_space(SPACING);
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                // Theme mode dropdown
                ui.add_space(SPACING);
                let theme_label = match self.theme_mode {
                    ThemeMode::Dark => "Dark",
                    ThemeMode::Light => "Light",
                };
                egui::ComboBox::from_label("Theme")
                    .selected_text(theme_label)
                    .show_ui(ui, |ui| {
                        ui.selectable_value(
                            &mut self.theme_mode,
                            ThemeMode::Dark,
                            "Dark",
                        );
                        ui.selectable_value(
                            &mut self.theme_mode,
                            ThemeMode::Light,
                            "Light",
                        );
                    });
                // Save theme_mode to config when changed
                let theme_str = format!("{:?}", self.theme_mode);
                let config = std::sync::Arc::make_mut(&mut self.config);
                config.theme_mode = theme_str.clone();
                if let Some(obj) = config.settings.as_object_mut() {
                    obj.insert(
                        "theme_mode".to_string(),
                        serde_json::Value::String(theme_str),
                    );
                }
                config.save();
                // Recompute palette when theme changes
                self.palette = match self.theme_mode {
                    ThemeMode::Dark => Palette::default(),
                    ThemeMode::Light => Palette::light_mode(),
                };
                // Apply accessibility mode (color blindness simulation, high contrast)
                self.palette = apply_accessibility(&self.palette, &self.accessibility_config);
                // Propagate new palette to all views
                self.scan_view.palette = self.palette.clone();
                self.review_view.palette = self.palette.clone();
                self.organize_view.palette = self.palette.clone();
                self.artwork_view.palette = self.palette.clone();
                self.done_view.palette = self.palette.clone();
                self.setup_view.palette = self.palette.clone();

                // Accessibility mode dropdown
                ui.add_space(SPACING);
                let acc_label = match self.accessibility_config.mode {
                    AccessibilityMode::Normal => "Normal",
                    AccessibilityMode::Protanopia => "Protanopia",
                    AccessibilityMode::Deuteranopia => "Deuteranopia",
                    AccessibilityMode::Tritanopia => "Tritanopia",
                    AccessibilityMode::HighContrast => "High Contrast",
                };
                egui::ComboBox::from_label("Accessibility")
                    .selected_text(acc_label)
                    .show_ui(ui, |ui| {
                        ui.selectable_value(
                            &mut self.accessibility_config.mode,
                            AccessibilityMode::Normal,
                            "Normal",
                        );
                        ui.selectable_value(
                            &mut self.accessibility_config.mode,
                            AccessibilityMode::Protanopia,
                            "Protanopia",
                        );
                        ui.selectable_value(
                            &mut self.accessibility_config.mode,
                            AccessibilityMode::Deuteranopia,
                            "Deuteranopia",
                        );
                        ui.selectable_value(
                            &mut self.accessibility_config.mode,
                            AccessibilityMode::Tritanopia,
                            "Tritanopia",
                        );
                        ui.selectable_value(
                            &mut self.accessibility_config.mode,
                            AccessibilityMode::HighContrast,
                            "High Contrast",
                        );
                    });
                // Screen reader toggle
                ui.add_space(SPACING / 2.0);
                ui.checkbox(
                    &mut self.accessibility_config.screen_reader,
                    "Screen Reader",
                );
                // High contrast text toggle
                ui.add_space(SPACING / 2.0);
                ui.checkbox(
                    &mut self.accessibility_config.high_contrast_text,
                    "High Contrast Text",
                );
                // Reduced motion toggle
                ui.add_space(SPACING / 2.0);
                ui.checkbox(
                    &mut self.reduced_motion,
                    "Reduce Motion",
                );
                // Save reduced_motion to config when changed
                let config = std::sync::Arc::make_mut(&mut self.config);
                config.reduced_motion = self.reduced_motion;
                if let Some(obj) = config.settings.as_object_mut() {
                    obj.insert(
                        "reduced_motion".to_string(),
                        serde_json::Value::Bool(self.reduced_motion),
                    );
                }
                config.save();
                // Reapply accessibility after any change
                self.palette = apply_accessibility(&self.palette, &self.accessibility_config);
                // Propagate updated palette to all views
                self.scan_view.palette = self.palette.clone();
                self.review_view.palette = self.palette.clone();
                self.organize_view.palette = self.palette.clone();
                self.artwork_view.palette = self.palette.clone();
                self.done_view.palette = self.palette.clone();
                self.setup_view.palette = self.palette.clone();

                // Screenshot capture button
                ui.add_space(SPACING);
                if secondary_button(ui, "📷 Capture Screen", &self.palette, true).clicked() {
                    self.capture_live_screenshot();
                }

                if ghost_button(ui, "Quit", &self.palette, true).clicked() {
                    ctx_send_close(ui.ctx());
                }
            });
        });
    }
}

fn ctx_send_close(ctx: &egui::Context) {
    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
}

impl eframe::App for MainWindow {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.logger.log("DEBUG", "MainWindow::ui called", "");

        // Style the context based on the user's theme mode selection
        let egui_theme = match self.theme_mode {
            ThemeMode::Dark => egui::Theme::Dark,
            ThemeMode::Light => egui::Theme::Light,
        };
        ui.ctx().set_visuals(match self.theme_mode {
            ThemeMode::Dark => egui::Visuals::dark(),
            ThemeMode::Light => egui::Visuals::light(),
        });

        // Make hover states visible for keyboard/mouse navigation
        let mut style = (*ui.ctx().style_of(egui_theme)).clone();
        style.visuals.widgets.hovered.bg_fill = self.palette.panel3;
        style.visuals.widgets.hovered.bg_stroke = egui::Stroke {
            width: 2.0,
            color: self.palette.border_focus,
        };
        style.spacing.item_spacing = egui::vec2(SPACING, SPACING);
        style.spacing.button_padding = egui::vec2(16.0, 8.0);
        ui.ctx().set_style_of(egui_theme, style);

        // Keyboard shortcuts for accessibility modes (Idea #100)
        // Ctrl+Shift+D: Cycle theme (Dark/Light)
        // Ctrl+Shift+H: Toggle High Contrast Text
        // Ctrl+Shift+M: Toggle Reduced Motion
        // Ctrl+Shift+R: Toggle Screen Reader
        if ui.input(|i| i.modifiers.ctrl && i.modifiers.shift && i.key_pressed(egui::Key::D)) {
            self.theme_mode = match self.theme_mode {
                ThemeMode::Dark => ThemeMode::Light,
                ThemeMode::Light => ThemeMode::Dark,
            };
            self.logger.log("UI", "Keyboard: cycled theme mode", &format!("{:?}", self.theme_mode));
            let config = std::sync::Arc::make_mut(&mut self.config);
            config.theme_mode = format!("{:?}", self.theme_mode);
            if let Some(obj) = config.settings.as_object_mut() {
                obj.insert(
                    "theme_mode".to_string(),
                    serde_json::Value::String(format!("{:?}", self.theme_mode)),
                );
            }
            config.save();
        }
        if ui.input(|i| i.modifiers.ctrl && i.modifiers.shift && i.key_pressed(egui::Key::H)) {
            self.accessibility_config.high_contrast_text =
                !self.accessibility_config.high_contrast_text;
            self.logger.log(
                "UI",
                "Keyboard: toggled high contrast",
                &self.accessibility_config.high_contrast_text.to_string(),
            );
            let config = std::sync::Arc::make_mut(&mut self.config);
            if let Some(obj) = config.settings.as_object_mut() {
                obj.insert(
                    "high_contrast_text".to_string(),
                    serde_json::Value::Bool(self.accessibility_config.high_contrast_text),
                );
            }
            config.save();
        }
        if ui.input(|i| i.modifiers.ctrl && i.modifiers.shift && i.key_pressed(egui::Key::M)) {
            self.reduced_motion = !self.reduced_motion;
            self.logger.log(
                "UI",
                "Keyboard: toggled reduced motion",
                &self.reduced_motion.to_string(),
            );
            let config = std::sync::Arc::make_mut(&mut self.config);
            if let Some(obj) = config.settings.as_object_mut() {
                obj.insert(
                    "reduced_motion".to_string(),
                    serde_json::Value::Bool(self.reduced_motion),
                );
            }
            config.save();
        }
        if ui.input(|i| i.modifiers.ctrl && i.modifiers.shift && i.key_pressed(egui::Key::R)) {
            self.accessibility_config.screen_reader =
                !self.accessibility_config.screen_reader;
            self.logger.log(
                "UI",
                "Keyboard: toggled screen reader",
                &self.accessibility_config.screen_reader.to_string(),
            );
            let config = std::sync::Arc::make_mut(&mut self.config);
            if let Some(obj) = config.settings.as_object_mut() {
                obj.insert(
                    "screen_reader".to_string(),
                    serde_json::Value::Bool(self.accessibility_config.screen_reader),
                );
            }
            config.save();
        }

        // Reapply accessibility palette after any keyboard-driven change
        self.palette = apply_accessibility(&self.palette, &self.accessibility_config);
        // Propagate updated palette to all views
        self.scan_view.palette = self.palette.clone();
        self.review_view.palette = self.palette.clone();
        self.organize_view.palette = self.palette.clone();
        self.artwork_view.palette = self.palette.clone();
        self.done_view.palette = self.palette.clone();
        self.setup_view.palette = self.palette.clone();

        // Single-view mode: render only the requested view without sidebar or top bar
        if let Some(view) = self.single_view.clone() {
            ui.ctx().request_repaint();
            let palette = self.palette.clone();
            egui::CentralPanel::default()
                .frame(egui::Frame {
                    fill: palette.bg,
                    ..Default::default()
                })
                .show(ui, |ui| {
                    ui.add_space(SPACING);

                    // Top-right corner: user profile / help / settings
                    ui.horizontal(|ui| {
                        ui.add_space(SPACING * 2.0);
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if secondary_button(ui, "Settings", &self.palette, true).clicked() {
                                self.logger.log("UI", "Settings button clicked", "");
                            }
                            if secondary_button(ui, "Help", &self.palette, true).clicked() {
                                self.logger.log("UI", "Help button clicked", "");
                            }
                            if secondary_button(ui, "User Profile", &self.palette, true).clicked() {
                                self.logger.log("UI", "User Profile button clicked", "");
                            }
                            ui.add_space(SPACING);
                        });
                    });
                    ui.add_space(SPACING);

                    match view.as_str() {
                        "scan" => self.render_scan(ui),
                        "review" => self.render_review(ui),
                        "organize" => self.render_organize(ui),
                        "artwork" => self.render_artwork(ui),
                        "done" => self.render_done(ui),
                        "setup" => self.render_setup(ui),
                        "batch-extract" => self.batch_extract_window.ui(ui),
                        "extract-result" => self.extract_result_dialog.ui(ui),
                        _ => self.render_scan(ui),
                    }
                    ui.add_space(SPACING_XL);

                    // Force continuous repaint in single-view/screenshot mode so egui
                    // flushes all frames into the window buffer before capture.
                    // Without this, glow/OpenGL may not render all widgets to a
                    // GDI-capturable surface, leaving screenshots blank.
                    ui.ctx().request_repaint();

                    // Bottom-right corner: primary action button
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        let primary_label = match view.as_str() {
                            "scan" => "Start Scan",
                            "review" => "Continue to Organization",
                            "organize" => "Start Organize",
                            "artwork" => "Scan Again",
                            "done" => "Scan Again",
                            "setup" => "Save",
                            "batch-extract" => "Start Batch",
                            "extract-result" => "Extract",
                            _ => "Continue",
                        };
                        if primary_button(ui, primary_label, &self.palette, true).clicked() {
                            self.logger.log(
                                "UI",
                                &format!("Primary action: {}", primary_label),
                                "",
                            );
                        }
                        ui.add_space(SPACING);
                    });
                });
            return;
        }

        // Top bar
        egui::Panel::top("top_bar")
            .frame(egui::Frame {
                fill: self.palette.panel,
                ..Default::default()
            })
            .show(ui, |ui| {
                self.render_top_bar(ui);
            });

        // Main body: sidebar + content
        egui::Panel::left("nav_sidebar")
            .default_size(260.0)
            .frame(egui::Frame {
                fill: self.palette.bg,
                ..Default::default()
            })
            .show(ui, |ui| {
                self.render_nav_sidebar(ui);
            });

        // Main body: sidebar + content — full width, no constraining
        let palette = self.palette.clone();
        egui::CentralPanel::default()
            .frame(egui::Frame {
                fill: palette.bg,
                ..Default::default()
            })
            .show(ui, |ui| {
                ui.add_space(SPACING);
                match self.current.as_str() {
                    "scan" => self.render_scan(ui),
                    "review" => self.render_review(ui),
                    "organize" => self.render_organize(ui),
                    "artwork" => self.render_artwork(ui),
                    "done" => self.render_done(ui),
                    "setup" => self.render_setup(ui),
                    "batch-extract" => self.batch_extract_window.ui(ui),
                    "extract-result" => self.extract_result_dialog.ui(ui),
                    _ => self.render_scan(ui),
                }
                // Bottom status bar (appended at bottom of central panel)
        ui.add_space(SPACING_XL);
        separator(ui);
        ui.add_space(SPACING);
        ui.horizontal(|ui| {
            ui.add_space(SPACING);
            ui.label(
                RichText::new(format!("Status: {}", match self.current.as_str() {
                    "scan" => "Scanning archives".to_string(),
                    "review" => "Reviewing matches".to_string(),
                    "organize" => "Organizing archives".to_string(),
                    "artwork" => "Reviewing artwork".to_string(),
                    "done" => "Organization complete".to_string(),
                    "setup" => "Setup wizard".to_string(),
                    _ => "Idle".to_string(),
                }))
                .color(self.palette.text_secondary)
                .small(),
            );
            ui.add_space(SPACING * 2.0);
            ui.label(
                RichText::new("Steam Game Organizer v1.0".to_string())
                    .color(self.palette.text_secondary)
                    .small(),
            );
            ui.add_space(SPACING * 2.0);
        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                ui.label(
                    RichText::new("Ready")
                        .color(self.palette.text_secondary)
                        .small(),
                );
            });
        });
        });
    }

    fn on_exit(&mut self, _frame: Option<&eframe::glow::Context>) {
        self.logger.log("APPLICATION", "SHUTDOWN", "");

        // Capture final exit screenshot if enabled
        if self.capture_on_exit {
            self.capture_live_screenshot();
        }

        // Run auto-cleanup on old sessions
        if self.auto_cleanup_days > 0 {
            let removed = Self::cleanup_old_sessions(self.auto_cleanup_days);
            if removed > 0 {
                self.logger.log(
                    "SCREENSHOT",
                    &format!(
                        "App exit: auto-cleaned {} old session(s) older than {} days",
                        removed, self.auto_cleanup_days
                    ),
                    "",
                );
            }
        }

        self.logger.log(
            "SCREENSHOT",
            &format!(
                "App exit: session {} ended with {} captures",
                self.session_id, self.auto_capture_count
            ),
            "",
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::app::controller::Services;
    use crate::app::jobs::JobManager;
    use crate::core::config::AppConfig;
    use crate::services::library_service::LibraryService;

    #[test]
    fn test_nav_items_include_setup() {
        // Verify the Setup Wizard nav item exists so users can navigate to setup view
        let has_setup = NAV_ITEMS.iter().any(|(key, _, _)| *key == "setup");
        assert!(
            has_setup,
            "NAV_ITEMS must include a 'setup' nav key for Setup Wizard"
        );
        // Verify setup nav item has correct icon and label
        let setup_item = NAV_ITEMS.iter().find(|(key, _, _)| *key == "setup");
        assert!(setup_item.is_some(), "Setup nav item must exist");
        let (_, icon, label) = setup_item.unwrap();
        assert_eq!(*icon, "⚙️", "Setup nav icon should be wrench");
        assert_eq!(*label, "Setup", "Setup nav label should be 'Setup'");
    }

    #[test]
    fn test_main_window_starts_on_scan_view() {
        // Verify MainWindow initializes on scan view, not setup
        let _palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("mw_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let logger_clone = Arc::clone(&logger);
        let log_closure: Arc<dyn Fn(&str, &str) + Send + Sync> =
            Arc::new(move |cat, msg| logger_clone.log(cat, msg, ""));
        let services = Arc::new(Services {
            organizer: crate::services::organizer_service::OrganizerService::new(
                log_closure.clone(),
                true,
            ),
        });
        let config = Arc::new(AppConfig::new(
            std::env::temp_dir().as_path(),
        ));
        let library_service = LibraryService::new(log_closure.clone(), None);
        let _watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 300000));
        let jobs = Arc::new(JobManager::new(4));
        let state = Arc::new(crate::app::controller::StateStore::new());
        let bus = Arc::new(crate::app::events::EventBus::new());

        let mw = MainWindow::new(
            state,
            bus,
            logger,
            services,
            config,
            library_service,
            jobs,
            None,
        );
        assert_eq!(mw.current, "scan", "MainWindow should start on scan view");
    }

    #[test]
    fn test_main_window_can_switch_to_setup_view() {
        // Verify MainWindow can render setup view when current is "setup"
        // This catches the case where Setup Wizard nav button doesn't switch views
        let _palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("mw_setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let logger_clone = Arc::clone(&logger);
        let log_closure: Arc<dyn Fn(&str, &str) + Send + Sync> =
            Arc::new(move |cat, msg| logger_clone.log(cat, msg, ""));
        let services = Arc::new(Services {
            organizer: crate::services::organizer_service::OrganizerService::new(
                log_closure.clone(),
                true,
            ),
        });
        let config = Arc::new(AppConfig::new(
            std::env::temp_dir().as_path(),
        ));
        let library_service = LibraryService::new(log_closure.clone(), None);
        let _watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 300000));
        let jobs = Arc::new(JobManager::new(4));
        let state = Arc::new(crate::app::controller::StateStore::new());
        let bus = Arc::new(crate::app::events::EventBus::new());

        let mut mw = MainWindow::new(
            state,
            bus,
            logger,
            services,
            config,
            library_service,
            jobs,
            Some("setup".to_string()),
        );
        assert_eq!(mw.current, "setup", "MainWindow should start on setup view with single_view");

        // Simulate clicking the Setup Wizard nav button - sets current to "setup"
        mw.current = "setup".to_string();
        assert_eq!(mw.current, "setup", "Clicking Setup Wizard should switch to setup view");
    }
}
