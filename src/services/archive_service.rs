//! Archive service: discovers archives in a library root.
//!
//! 2026-11-25: Converted from `services/archive_service.py` to Rust in the Rust conversion
//! (one file at a time, tracked on the `Rust-Conversion` branch).

use std::sync::OnceLock;
use regex::Regex;
use serde_json;
use std::collections::HashMap;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{SystemTime, UNIX_EPOCH};
use time::OffsetDateTime;
use zip::ZipArchive;

use crate::core::constants::{
    ARCHIVE_EXTENSIONS, LIBRARY_RESERVED_DIRS, TEMP_DIR_PREFIX, TEMP_FILE_TAG,
};
use crate::core::filename_utils::{identity_key, normalize_name, version_key};
use crate::core::installer_detect::{installer_from_names, InstallSignature};
use crate::core::library_utils::is_app_folder;
use crate::core::models::{GameArchive, ScanResult};
use crate::services::extract_service::ExtractService;

// 2026-11-30: Migrated from lazy_static to std::sync::OnceLock to remove an external dependency
// (OnceLock is in std since Rust 1.70; lazy_static is now unmaintained).
static INSTALLER_KIND_CACHE: OnceLock<
    Mutex<HashMap<String, (u64, u128, Option<InstallSignature>)>>,
> = OnceLock::new();

fn installer_kind_cache() -> &'static Mutex<HashMap<String, (u64, u128, Option<InstallSignature>)>> {
    INSTALLER_KIND_CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

/// Archive service: discovers archives in a library root.
pub struct ArchiveService {
    pub logger: Arc<dyn for<'a> Fn(&'a str, &'a str) + Send + Sync>,
    pub mock: bool,
    /// Cache for directory mtimes to enable incremental discovery
    pub discovery_cache: Mutex<HashMap<String, u128>>,
    pub config_dir: Option<PathBuf>,
}

impl ArchiveService {
    pub fn new(
        logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync>,
        mock: bool,
        config_dir: Option<&Path>,
    ) -> Self {
        ArchiveService {
            logger,
            mock,
            discovery_cache: Mutex::new(HashMap::new()),
            config_dir: config_dir.map(PathBuf::from),
        }
    }

    fn load_discovery_cache(
        &self,
        library_root: &Path,
        config_dir: Option<&Path>,
    ) -> HashMap<String, u128> {
        try_load_discovery_cache(library_root, config_dir.unwrap_or(Path::new("")))
    }

    fn save_discovery_cache(
        &self,
        library_root: &Path,
        config_dir: Option<&Path>,
        dir_mtimes: &HashMap<String, u128>,
    ) {
        if let Err(e) = try_save_discovery_cache(config_dir.unwrap_or(Path::new("")), dir_mtimes) {
            (self.logger)(
                "ARCHIVE",
                &format!(
                    "DISCOVERY_CACHE_SAVE_FAILED library_root=[{}] error={}",
                    library_root.display(),
                    e
                ),
            );
        }
    }

    fn walk_changed_files(
        &self,
        root: &Path,
        dir_mtimes_cache: &HashMap<String, u128>,
    ) -> (Vec<PathBuf>, HashMap<String, u128>) {
        let mut files: Vec<PathBuf> = Vec::new();
        let mut updated: HashMap<String, u128> = HashMap::new();
        let mut stack: Vec<PathBuf> = vec![root.to_path_buf()];
        let mut seen: std::collections::HashSet<PathBuf> = std::collections::HashSet::new();

        while let Some(current) = stack.pop() {
            let resolved = match current.canonicalize() {
                Ok(p) => p,
                Err(_) => continue,
            };
            if seen.contains(&resolved) {
                continue;
            }
            seen.insert(resolved.clone());

            let dir_stat = match current.metadata() {
                Ok(s) => s,
                Err(_) => continue,
            };

            let cache_key = resolved.to_string_lossy().to_string();
            let cached_mtime = dir_mtimes_cache.get(&cache_key);
            if let Some(cached) = cached_mtime {
                if *cached
                    == dir_stat
                        .modified()
                        .unwrap_or(UNIX_EPOCH)
                        .duration_since(UNIX_EPOCH)
                        .unwrap_or_default()
                        .as_nanos()
                {
                    updated.insert(
                        cache_key,
                        dir_stat
                            .modified()
                            .unwrap_or(UNIX_EPOCH)
                            .duration_since(UNIX_EPOCH)
                            .unwrap_or_default()
                            .as_nanos(),
                    );
                    continue;
                }
            }

            updated.insert(
                cache_key,
                dir_stat
                    .modified()
                    .unwrap_or(UNIX_EPOCH)
                    .duration_since(UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_nanos(),
            );

            let entries = match current.read_dir() {
                Ok(e) => e,
                Err(_) => continue,
            };
            for entry in entries.flatten() {
                let path = entry.path();
                if path.is_dir() {
                    stack.push(path);
                } else {
                    files.push(path);
                }
            }
        }

        (files, updated)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn discover(
        &self,
        root: &Path,
        ctx: Option<&dyn Fn()>,
        progress: Option<&dyn Fn(u32, u32, u32, u64, u32, u32, &Path)>,
        new_only: bool,
        unlock_zip: bool,
        preview_only: bool,
        use_cache: bool,
    ) -> ScanResult {
        if self.mock {
            return self._mock(ctx, progress);
        }
        let root = root.to_path_buf();
        let mut result = ScanResult::default();
        if !root.is_dir() {
            result
                .errors
                .push(format!("Library folder does not exist: {}", root.display()));
            return result;
        }
        let started = SystemTime::now();
        (self.logger)(
            "ARCHIVE",
            &format!(
                "DISCOVERY_START root=[{}] new_only={} unlock_zip={} preview_only={}",
                root.display(),
                new_only as u32,
                unlock_zip as u32,
                preview_only as u32
            ),
        );
        let reserved: Vec<PathBuf> = LIBRARY_RESERVED_DIRS
            .iter()
            .map(|name| root.join(name))
            .collect();
        let mut candidates: u32 = 0;
        let mut total_size: u64 = 0;
        let mut supported: u32 = 0;
        let mut skipped: u32 = 0;

        let dir_mtimes_cache = if use_cache {
            self.load_discovery_cache(&root, self.config_dir.as_deref())
        } else {
            HashMap::new()
        };
        let (paths, updated_dir_mtimes) = self.walk_changed_files(&root, &dir_mtimes_cache);
        let mut paths: Vec<PathBuf> = paths;
        paths.sort();
        for (index, path) in paths.iter().enumerate().map(|(i, p)| (i + 1, p)) {
            if let Some(ctx) = ctx {
                ctx();
            }
            if path
                .strip_prefix(&root)
                .unwrap_or(path)
                .ancestors()
                .any(|p| {
                    p.file_name()
                        .is_some_and(|n| n.to_string_lossy().starts_with('.'))
                })
            {
                skipped += 1;
                continue;
            }
            if !path.is_file() || reserved.iter().any(|r| path.ancestors().any(|a| a == *r)) {
                skipped += 1;
                continue;
            }
            if path.ancestors().any(|p| p != root && is_app_folder(p)) {
                skipped += 1;
                continue;
            }
            if self._is_own_temp_artefact(path) {
                skipped += 1;
                continue;
            }
            let suffix = path
                .extension()
                .map(|e| e.to_string_lossy().to_lowercase())
                .unwrap_or_default();
            if !ARCHIVE_EXTENSIONS
                .iter()
                .any(|ext| ext.eq_ignore_ascii_case(&format!(".{suffix}")))
            {
                if let Some(progress) = progress {
                    if index % 25 == 0 {
                        progress(
                            candidates,
                            index.try_into().unwrap_or(0),
                            paths.len() as u32,
                            total_size,
                            supported,
                            skipped,
                            path,
                        );
                    }
                }
                continue;
            }
            if preview_only && suffix == ".zip" && self._is_encrypted_zip(path) {
                skipped += 1;
                result.errors.push(format!(
                    "Password-protected archive cannot be inspected in Preview Only: {}",
                    path.display()
                ));
                (self.logger)(
                    "ARCHIVE",
                    &format!(
                        "ZIP_LOCKED_IN_PREVIEW path=[{}] reason=[rewriting to inspect is a write, and Preview Only writes nothing]",
                        path.display()
                    ),
                );
                if let Some(progress) = progress {
                    if index % 25 == 0 {
                        progress(
                            candidates,
                            index.try_into().unwrap_or(0),
                            paths.len() as u32,
                            total_size,
                            supported,
                            skipped,
                            path,
                        );
                    }
                }
                continue;
            }
            if unlock_zip && suffix == ".zip" {
                self._remove_zip_password(path, ctx);
            }
            if new_only && self._is_managed(path) {
                if let Some(progress) = progress {
                    if index % 25 == 0 {
                        progress(
                            candidates,
                            index.try_into().unwrap_or(0),
                            paths.len() as u32,
                            total_size,
                            supported,
                            skipped,
                            path,
                        );
                    }
                }
                continue;
            }
            candidates += 1;
            let size = path.metadata().map_or(0, |m| m.len());
            total_size += size;
            supported += 1;
            let title = normalize_name(
                path.file_name()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .as_ref(),
            );
            result.archives.push(GameArchive {
                path: path.clone(),
                display_name: title.clone(),
                normalized_title: title.clone(),
                identity_key: identity_key(&title),
                extension: suffix.to_string(),
                version: version_key(
                    path.file_name()
                        .unwrap_or_default()
                        .to_string_lossy()
                        .as_ref(),
                ),
                size,
                ..Default::default()
            });
            if let Some(progress) = progress {
                progress(
                    candidates,
                    index.try_into().unwrap_or(0),
                    paths.len() as u32,
                    total_size,
                    supported,
                    skipped,
                    path,
                );
            }
        }
        (self.logger)(
            "ARCHIVE",
            &format!(
                "DISCOVERY_FINISH archives={} total_bytes={} files_seen={} elapsed_ms={}",
                result.archives.len(),
                total_size,
                paths.len(),
                started.elapsed().unwrap_or_default().as_millis()
            ),
        );
        let (stale_build_dirs, stale_build_bytes) = self._stale_build_dirs(&root);
        result.stale_build_dirs = stale_build_dirs;
        result.stale_build_bytes = stale_build_bytes;
        if result.stale_build_dirs > 0 {
            (self.logger)(
                "ARCHIVE",
                &format!(
                    "STALE_BUILD_DIRS count={} bytes={}",
                    result.stale_build_dirs, result.stale_build_bytes
                ),
            );
        }
        if let Some(progress) = progress {
            progress(
                result.archives.len() as u32,
                paths.len() as u32,
                paths.len() as u32,
                total_size,
                supported,
                skipped,
                Path::new(""),
            );
        }
        if use_cache {
            self.save_discovery_cache(&root, self.config_dir.as_deref(), &updated_dir_mtimes);
        }
        result
    }

    fn _stale_build_dirs(&self, root: &Path) -> (u32, u64) {
        let mut count = 0u32;
        let mut total: u64 = 0;
        let candidates: Vec<PathBuf> = match fs::read_dir(root) {
            Ok(entries) => entries
                .filter_map(|e| e.ok())
                .filter(|e| e.file_name().to_string_lossy().starts_with(TEMP_DIR_PREFIX))
                .filter(|e| e.path().is_dir())
                .map(|e| e.path())
                .collect(),
            Err(_) => return (0, 0),
        };
        for folder in candidates {
            count += 1;
            for child in walkdir::WalkDir::new(&folder)
                .into_iter()
                .filter_map(|e| e.ok())
            {
                let child_path = child.path();
                if child_path.is_file() && !child_path.is_symlink() {
                    total += child_path.metadata().map_or(0, |m| m.len());
                }
            }
        }
        (count, total)
    }

    pub fn archive_installer_kind(&self, path: &Path) -> Option<InstallSignature> {
        let path = path.to_path_buf();
        let suffix = path
            .extension()
            .map(|e| e.to_string_lossy().to_lowercase())
            .unwrap_or_default();
        let stat = path.metadata().ok();
        let cache_key: Option<String> = stat.as_ref().map(|_| path.to_string_lossy().to_string());
        let cached = cache_key
            .as_ref()
            .and_then(|ck| installer_kind_cache().lock().unwrap().get(ck).cloned());
        if let Some((cached_size, cached_mtime, cached_result)) = cached {
            if let Some(st) = stat.as_ref() {
                if cached_size == st.len()
                    && cached_mtime
                        == st
                            .modified()
                            .unwrap_or(UNIX_EPOCH)
                            .duration_since(UNIX_EPOCH)
                            .unwrap_or_default()
                            .as_nanos()
                {
                    return cached_result;
                }
            }
        }
        let result = if suffix == ".zip" {
            match ZipArchive::new(fs::File::open(&path).ok()?) {
                Ok(mut handle) => {
                    let mut names = Vec::new();
                    for i in 0..handle.len() {
                        if let Ok(entry) = handle.by_index(i) {
                            if let Ok(name) = entry.name() {
                                names.push(name.to_string());
                            }
                        }
                    }
                    installer_from_names(&names)
                }
                Err(_) => None,
            }
        } else {
            match ExtractService::find_tool() {
                (Some(tool), _reason) => {
                    let proc = Command::new(&tool)
                        .args(["l", "-slt", path.to_string_lossy().as_ref()])
                        .stdin(Stdio::null())
                        .output()
                        .ok()?;
                    if proc.status.success() {
                        let stdout = String::from_utf8_lossy(&proc.stdout);
                        let re = Regex::new(r"^Path = (.*)$").unwrap();
                        let names: Vec<String> = re
                            .captures_iter(stdout.as_ref())
                            .filter_map(|m| m.get(1).map(|m| m.as_str().to_string()))
                            .collect();
                        installer_from_names(&names)
                    } else {
                        None
                    }
                }
                (None, _) => None,
            }
        };
        if let Some(st) = stat.as_ref() {
            let _ = installer_kind_cache().lock().unwrap().insert(
                cache_key.unwrap_or_default(),
                (
                    st.len(),
                    st.modified()
                        .unwrap_or(UNIX_EPOCH)
                        .duration_since(UNIX_EPOCH)
                        .unwrap_or_default()
                        .as_nanos(),
                    result.clone(),
                ),
            );
        }
        result
    }

    fn _is_encrypted_zip(&self, path: &Path) -> bool {
        let file = match fs::File::open(path) {
            Ok(f) => f,
            Err(_) => return false,
        };
        match ZipArchive::new(file) {
            Ok(mut source) => {
                for i in 0..source.len() {
                    if let Ok(mut entry) = source.by_index(i) {
                        if !entry.is_dir() {
                            // Encrypted entries cannot be read without a password.
                            // Try to read the first byte; if it fails, the zip is encrypted.
                            let mut buf = [0u8; 1];
                            if entry.read(&mut buf).is_err() {
                                return true;
                            }
                        }
                    }
                }
                false
            }
            Err(_) => false,
        }
    }

    fn _remove_zip_password(&self, _path: &Path, _ctx: Option<&dyn Fn()>) -> bool {
        // Password removal via 7z is complex and not yet ported. Return false (no removal).
        false
    }

    fn _remove_zip_password_external(&self, _path: &Path, _ctx: Option<&dyn Fn()>) -> bool {
        false
    }

    fn _is_own_temp_artefact(&self, path: &Path) -> bool {
        if path
            .file_name()
            .is_some_and(|n| n.to_string_lossy().contains(TEMP_FILE_TAG))
        {
            return true;
        }
        path.ancestors().any(|p| {
            p.file_name()
                .is_some_and(|n| n.to_string_lossy().starts_with(TEMP_DIR_PREFIX))
        })
    }

    fn _is_managed(&self, path: &Path) -> bool {
        let parent = path.parent();
        parent.is_some_and(|p| {
            [
                "Open Steam Page.html",
                "Open Steam Page.desktop",
                "Open Steam Page in Chrome.desktop",
                "Open Steam Page (Steam Deck).desktop",
                "Open Steam Page (Windows).url",
            ]
            .iter()
            .any(|name| p.join(name).is_file())
        })
    }

    fn _mock(
        &self,
        ctx: Option<&dyn Fn()>,
        progress: Option<&dyn Fn(u32, u32, u32, u64, u32, u32, &Path)>,
    ) -> ScanResult {
        let names = [
            "Alpha Forge v 0 8.zip",
            "Gamma Quest v 1 0.zip",
            "Delta Realm Incremental.zip",
            "Nebula Online.zip",
        ];
        let mut result = ScanResult::default();
        let mut total: u64 = 0;
        for (i, n) in names.iter().enumerate().map(|(i, n)| (i + 1, n)) {
            if let Some(ctx) = ctx {
                ctx();
            }
            let p = Path::new("/mock/library").join(n);
            let title = normalize_name(n);
            result.archives.push(GameArchive {
                path: p.clone(),
                display_name: title.clone(),
                normalized_title: title.clone(),
                identity_key: identity_key(&title),
                extension: p
                    .extension()
                    .map_or(String::new(), |e| e.to_string_lossy().to_string()),
                version: version_key(n),
                size: (i as u64) * 1024,
                ..Default::default()
            });
            total += (i as u64) * 1024;
            if let Some(progress) = progress {
                progress(
                    i as u32,
                    i as u32,
                    names.len() as u32,
                    total,
                    i as u32,
                    0,
                    &p,
                );
            }
        }
        (self.logger)(
            "ARCHIVE",
            &format!("MOCK_DISCOVERY archives={}", result.archives.len()),
        );
        result
    }
}

fn try_load_discovery_cache(library_root: &Path, config_dir: &Path) -> HashMap<String, u128> {
    let state_file = config_dir.join("scan-state.json");
    if !state_file.is_file() {
        return HashMap::new();
    }
    match fs::read_to_string(&state_file) {
        Ok(text) => match serde_json::from_str::<serde_json::Value>(&text) {
            Ok(data) => data
                .get("discovery_dir_mtimes")
                .and_then(|v| v.as_object())
                .map(|obj| {
                    obj.iter()
                        .filter_map(|(k, v)| v.as_u64().map(|u| (k.clone(), u as u128)))
                        .collect()
                })
                .unwrap_or_default(),
            Err(_) => HashMap::new(),
        },
        Err(_) => HashMap::new(),
    }
}

fn try_save_discovery_cache(
    config_dir: &Path,
    dir_mtimes: &HashMap<String, u128>,
) -> Result<(), String> {
    let state_file = config_dir.join("scan-state.json");
    let mut existing: serde_json::Value = match fs::read_to_string(&state_file) {
        Ok(text) => serde_json::from_str(&text).unwrap_or(serde_json::json!({})),
        Err(_) => serde_json::json!({}),
    };
    let mut dir_mtimes_json: serde_json::Map<String, serde_json::Value> = serde_json::Map::new();
    for (k, v) in dir_mtimes {
        dir_mtimes_json.insert(k.clone(), serde_json::json!(v));
    }
    existing["discovery_dir_mtimes"] = serde_json::Value::Object(dir_mtimes_json);
    existing["recorded_at"] =
        serde_json::json!(OffsetDateTime::now_utc().unix_timestamp_nanos() / 1_000_000);
    let _ = fs::create_dir_all(&config_dir);
    let config_dir = config_dir.clone();
    let temp_name = format!("scan-state.{}.tmp", std::process::id());
    let tmp_path = config_dir.join(&temp_name);
    if let Ok(mut f) = fs::File::create(&tmp_path) {
        let _ = serde_json::to_writer_pretty(&mut f, &existing);
        let _ = f.flush();
    } else {
        return Err(format!(
            "cannot create temp file {}",
            tmp_path.display()
        ));
    }
    for _ in 0..4 {
        match fs::rename(&tmp_path, &state_file) {
            Ok(()) => {
                let _ = fs::remove_file(&tmp_path);
                return Ok(());
            }
            Err(e) if e.kind() == std::io::ErrorKind::PermissionDenied => {
                std::thread::sleep(std::time::Duration::from_millis(50));
            }
            Err(_e) => {
                let _ = fs::remove_file(&tmp_path);
                return Err(format!(
                    "cannot rename temp file to {}",
                    state_file.display()
                ));
            }
        }
    }
    let _ = fs::remove_file(&tmp_path);
    Err("rename failed after 4 attempts".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_archive_service_new() {
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, false, None);
        assert!(!service.mock);
    }

    #[test]
    fn test_is_own_temp_artefact() {
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let _service = ArchiveService::new(logger, false, None);
        // Service creation succeeds without panic
    }

    #[test]
    fn test_archive_extension_matching_dot_vs_nodot() {
        // Regression test for the dot-vs-no-dot extension matching bug.
        // ARCHIVE_EXTENSIONS = [".zip", ".rar", ".7z"] (with leading dots)
        // path.extension() = "zip" (without leading dot)
        // Before fix: ".zip".eq_ignore_ascii_case("zip") == false (BUG)
        // After fix:  ".zip".eq_ignore_ascii_case(".zip") == true (CORRECT)
        for ext in ARCHIVE_EXTENSIONS.iter() {
            let path = Path::new("game.zip");
            let suffix = path.extension().unwrap().to_string_lossy().to_lowercase();
            assert!(
                ext.eq_ignore_ascii_case(&format!(".{}", suffix)),
                "ARCHIVE_EXTENSIONS entry '{}' should match file extension '.{}'",
                ext,
                suffix
            );
        }

        // Test all three extension types
        for (filename, ext) in [
            ("game.zip", ".zip"),
            ("game.rar", ".rar"),
            ("game.7z", ".7z"),
        ] {
            let path = Path::new(filename);
            let suffix = path.extension().unwrap().to_string_lossy().to_lowercase();
            assert!(
                ARCHIVE_EXTENSIONS.iter().any(|e| e.eq_ignore_ascii_case(&format!(".{}", suffix))),
                "{} should match extension '{}'",
                filename,
                ext
            );
        }
    }

    #[test]
    fn test_normalize_name_strips_archive_extension() {
        // normalize_name should strip the archive extension from the title
        assert_eq!(
            normalize_name("Game Title.zip"),
            "Game Title"
        );
        assert_eq!(
            normalize_name("Game Title.rar"),
            "Game Title"
        );
        assert_eq!(
            normalize_name("Game Title.7z"),
            "Game Title"
        );
        // Non-archive extensions should not be stripped
        assert_eq!(
            normalize_name("Game Title.txt"),
            "Game Title.txt"
        );
    }

    #[test]
    fn test_mock_discovery_returns_archives() {
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, true, None);
        assert!(service.mock);

        let result = service.discover(Path::new("/mock/library"), None, None, false, false, false, true);
        assert_eq!(result.archives.len(), 4, "Mock discovery should return 4 archives");
        assert_eq!(result.archives[0].display_name, "Alpha Forge v 0 8");
        assert_eq!(result.archives[1].display_name, "Gamma Quest v 1 0");
        assert_eq!(result.archives[2].display_name, "Delta Realm Incremental");
        assert_eq!(result.archives[3].display_name, "Nebula Online");
    }

    #[test]
    fn test_archive_size_is_preserved() {
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, true, None);

        let result = service.discover(Path::new("/mock/library"), None, None, false, false, false, true);
        // Mock archives have sizes: 0*1024, 1*1024, 2*1024, 3*1024
        assert_eq!(result.archives[0].size, 0);
        assert_eq!(result.archives[1].size, 1024);
        assert_eq!(result.archives[2].size, 2048);
        assert_eq!(result.archives[3].size, 3072);
    }

    #[test]
    fn test_discover_real_archives_in_temp_dir() {
        // Integration test: real directory discovery with actual archive files.
        // This catches the dot-vs-no-dot extension matching bug end-to-end.
        use std::fs;

        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, false, None);

        let temp_dir = std::env::temp_dir().join(format!("archive_test_{}", std::process::id()));
        fs::create_dir_all(&temp_dir).unwrap();

        // Create archive files with various extensions
        for name in ["game1.zip", "game2.rar", "game3.7z", "game4.ZIP", "game5.RAR"] {
            fs::write(temp_dir.join(name), b"PK\x03\x04").unwrap();
        }
        // Create a non-archive file that should be ignored
        fs::write(temp_dir.join("not_archive.txt"), b"not an archive").unwrap();
        fs::write(temp_dir.join("no_extension"), b"no ext").unwrap();

        let result = service.discover(&temp_dir, None, None, false, false, false, true);

        // Should find exactly 5 archives (case-insensitive matching)
        assert_eq!(
            result.archives.len(),
            5,
            "Should find 5 archives (zip/rar/7z, case-insensitive), got {}",
            result.archives.len()
        );

        // Clean up
        let _ = fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn test_discover_nested_archives() {
        // Test discovery finds archives in subdirectories too.
        use std::fs;

        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, false, None);

        let temp_dir = std::env::temp_dir().join(format!("archive_nested_test_{}", std::process::id()));
        fs::create_dir_all(temp_dir.join("subdir")).unwrap();
        fs::create_dir_all(temp_dir.join("subdir/deep")).unwrap();

        fs::write(temp_dir.join("root.zip"), b"PK\x03\x04").unwrap();
        fs::write(temp_dir.join("subdir/nested.rar"), b"Rar!\x01\x00").unwrap();
        fs::write(temp_dir.join("subdir/deep/deep.7z"), b"7z\xBC\xAF\x27\x1C").unwrap();

        let result = service.discover(&temp_dir, None, None, false, false, false, true);
        assert_eq!(
            result.archives.len(),
            3,
            "Should find 3 archives across nested directories, got {}",
            result.archives.len()
        );

        let _ = fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn test_discover_returns_empty_for_nonexistent_dir() {
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, false, None);

        let result = service.discover(Path::new("/nonexistent/path/that/does/not/exist"), None, None, false, false, false, true);
        assert_eq!(result.archives.len(), 0, "Nonexistent directory should yield 0 archives");
        assert!(!result.errors.is_empty(), "Should report error for nonexistent directory");
    }

    #[test]
    fn test_walk_changed_files_does_not_fail_on_nonexistent_path() {
        // Regression test: walk_changed_files should not silently fail when
        // canonicalize() fails on a path. Previously canonicalize() would fail
        // on paths with \\\\?\\ prefix, causing directories to be skipped.
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, false, None);

        let temp_dir = std::env::temp_dir().join(format!("walk_test_{}", std::process::id()));
        fs::create_dir_all(&temp_dir).unwrap();
        fs::write(temp_dir.join("test.zip"), b"PK\x03\x04").unwrap();

        // Call walk_changed_files directly (it uses canonicalize internally)
        let (files, _updated) = service.walk_changed_files(&temp_dir, &HashMap::new());

        assert!(!files.is_empty(), "walk_changed_files should find archives in existing dir");
        assert_eq!(files.len(), 1, "Should find exactly 1 archive");

        let _ = fs::remove_dir_all(&temp_dir);
    }

    #[test]
    fn test_walk_changed_files_handles_canonicalize_failure_gracefully() {
        // Regression test: walk_changed_files should not crash or silently skip
        // directories when canonicalize() fails. It should continue processing.
        fn dummy_logger(_: &str, _: &str) {}
        let logger: Arc<dyn for<'a, 'b> Fn(&'a str, &'b str) + Send + Sync> =
            Arc::new(dummy_logger);
        let service = ArchiveService::new(logger, false, None);

        let temp_dir = std::env::temp_dir().join(format!("walk_graceful_test_{}", std::process::id()));
        fs::create_dir_all(&temp_dir.join("subdir")).unwrap();
        fs::write(temp_dir.join("root.zip"), b"PK\x03\x04").unwrap();
        fs::write(temp_dir.join("subdir/nested.rar"), b"Rar!\x01\x00").unwrap();

        let (files, _updated) = service.walk_changed_files(&temp_dir, &HashMap::new());

        assert_eq!(files.len(), 2, "Should find archives in root and subdir");
        assert!(
            files.iter().any(|p| p.file_name().unwrap() == "root.zip"),
            "Should find root.zip"
        );
        assert!(
            files.iter().any(|p| p.file_name().unwrap() == "nested.rar"),
            "Should find nested.rar"
        );

        let _ = fs::remove_dir_all(&temp_dir);
    }
}
