//! `safe_folder_name` was moved here during a module split so the original file
//! stays under the size threshold. Import it from here instead of defining it
//! inline.
//!
//! 2026-11-24: Converted from `core/safe_folder_name.py` to Rust in the Rust conversion
//! (one file at a time, tracked on the `Rust-Conversion` branch).

use std::sync::OnceLock;
use regex::Regex;

// 2026-11-30: Migrated from lazy_static to std::sync::OnceLock to remove an external dependency
// (OnceLock is in std since Rust 1.70; lazy_static is now unmaintained).
static UNSAFE_CHARS: OnceLock<Regex> = OnceLock::new();
static RESERVED_NAMES: OnceLock<Vec<String>> = OnceLock::new();

fn unsafe_chars() -> &'static Regex {
    UNSAFE_CHARS.get_or_init(|| {
        Regex::new(r#"[<>:"/\\|?*\x00-\x1f]"#).expect("UNSAFE_CHARS regex is valid")
    })
}

fn reserved_names() -> &'static Vec<String> {
    RESERVED_NAMES.get_or_init(|| {
        let mut names: Vec<String> = vec![
            "con".to_string(),
            "prn".to_string(),
            "aux".to_string(),
            "nul".to_string(),
        ];
        for i in 1..=9 {
            names.push(format!("com{i}"));
            names.push(format!("lpt{i}"));
        }
        names
    })
}

/// A single path component that is safe on every filesystem this can land on.
///
/// Windows reserved device names and a trailing dot or space are stripped too: the catalog that supplies
/// these names may sit on a synced or shared folder, and a folder named "CON" is unusable
/// the moment it reaches one.
pub fn safe_folder_name(text: &str, fallback: &str) -> String {
    let cleaned = unsafe_chars().replace_all(text, " ");
    let cleaned = cleaned.replace(|c: char| c.is_whitespace(), " ");
    let cleaned = cleaned.trim().trim_matches(|c| c == ' ' || c == '.');
    if cleaned.is_empty()
        || reserved_names()
            .iter()
            .any(|r| cleaned.eq_ignore_ascii_case(r))
    {
        return fallback.to_string();
    }
    cleaned.chars().take(120).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_safe_folder_name_normal() {
        assert_eq!(safe_folder_name("My Game", "Extracted"), "My Game");
    }

    #[test]
    fn test_safe_folder_name_unsafe_chars() {
        assert_eq!(safe_folder_name("My<Game>", "Extracted"), "My Game");
    }

    #[test]
    fn test_safe_folder_name_reserved() {
        assert_eq!(safe_folder_name("CON", "Extracted"), "Extracted");
        assert_eq!(safe_folder_name("COM1", "Extracted"), "Extracted");
    }

    #[test]
    fn test_safe_folder_name_empty() {
        assert_eq!(safe_folder_name("", "Extracted"), "Extracted");
    }

    #[test]
    fn test_safe_folder_name_trailing_dot_space() {
        assert_eq!(safe_folder_name("Game . ", "Extracted"), "Game");
    }
}
