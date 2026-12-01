//! Tools modules: build and utility scripts.
//!
//! Ported from `tools/*.py`.
//!
//! 2026-11-25: Rust conversion from `tools/*.py` in the Rust conversion.

pub mod archive_encryption_scanner;
pub mod build_installer;
pub mod capture_screens;
pub mod crash_recovery;
pub mod dependency_audit;
pub mod duplicate_detector;
pub mod library_health_scan;
pub mod quality_gate;
pub mod sandbox;
pub mod screenshot_gallery;
pub mod screenshot_to_text; // 2026-11-30: Added screenshot-to-text braille rendering tool for UI design review
pub mod steam_match_confidence;
pub mod steamcmd_check;
pub mod system_diagnostics;
pub mod ui_issue_tracker; // 2026-12-01: UI issue tracker for session-based screenshot analysis
