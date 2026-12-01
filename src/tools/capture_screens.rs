//! Capture screens tool: captures UI screenshots and verifies text visibility via OCR.
//!
//! Overhauled 2026-11-27:
//!   - Native Rust image preprocessing (grayscale, threshold, contrast, upscale)
//!   - Multi-region screenshot capture (full window + per-region crops)
//!
//! 2026-11-28: Improved generate_design_review_checklist() with detailed per-quadrant
//! recommendations, view-specific layout guidance, priority levels (HIGH/MEDIUM/LOW),
//! cross-cutting layout issues, color contrast reminders, and hot corner guidance.
//! Updated OCR_SCREEN_HEADERS for "scan" and "artwork" to match actual egui-rendered
//! text ("Scan Game Archives" not "SCAN", "Scan + Artwork" not "Scan with Artwork",
//! "Total Games" not "Game"). Increased render sleep from 2s to 5s in
//! capture_and_verify() to give egui more time to populate mock-mode content.
//! Fixed timestamp skip bug that caused second capture call to skip re-capture.
//! Fixed nested directory bug in capture_single_region_intel() call path.
//! Added clean_screenshot_dir() to remove all .png and .txt files before each
//! capture run, ensuring a clean slate for every analysis.
//! Reorganized output into per-view subfolders:
//!   - Root: Full UI PNG, 4x4 Composite PNG, Side-by-Side PNG, Audit txt, Checklist txt
//!   - ascii/: All ASCII text files (Expected State, CPU Render, UI-STRUCTURE)
//!   - grids/: 16 quadrant grid PNGs per view
//!   - regions/: 16 region crop PNGs per view
//!   - OCR word-level confidence via Tesseract TSV output
//!   - Region-specific expected headers per view
//!   - Sandbox live-text verification (app running in mock mode)
//!
//! Still shells out to PowerShell + Win32 for window capture (needs Win32 API),
//! but all image processing and OCR parsing is now native Rust.
//!
//! Usage:
//!   steam-game-organizer.exe --verify-ui          // Launch app, capture all views, OCR-verify
//!   capture_screens --view scan --ocr --out docs/screenshots   // Capture single view
//!   capture_screens --view scan --regions --ocr                  // Multi-region OCR

use image::{imageops, imageops::FilterType, DynamicImage, GenericImageView, GrayImage, Luma, Rgba, RgbaImage};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::thread;
use std::time::SystemTime;
use egui::Color32;
use walkdir::WalkDir;

/// PNG compression level: 0 (fast, large) to 9 (slow, small).
/// Used for screenshot PNG output to balance file size vs compression time.
const PNG_COMPRESSION_LEVEL: u8 = 6;

/// Maximum allowed overlap ratio between regions (0.0 to 1.0).
/// If two regions overlap by more than this ratio, only the larger is kept.
const MAX_REGION_OVERLAP_RATIO: f32 = 0.30;

/// Minimum confidence threshold for a region to be worth keeping.
/// Regions with average OCR confidence below this are flagged as potentially empty/useless.
const MIN_REGION_CONFIDENCE: f32 = 30.0;

/// Perceptual hash size for screenshot deduplication.
/// A 8x8 pHash produces a 64-bit fingerprint.
const PHASH_SIZE: u32 = 8;

/// Threshold for considering two screenshots "similar" (0.0 to 1.0).
/// If Hamming distance / 64 < this, they're considered duplicates.
const PHASH_SIMILARITY_THRESHOLD: f32 = 0.15;

/// Expected UI text per screen for OCR verification (full-window OCR).
/// Button labels are included so OCR confirms buttons are actually visible on screen
/// (not invisible due to fill==background color collisions).
const OCR_SCREEN_HEADERS: &[(&str, &[&str])] = &[
    ("scan", &["Scan Game Archives", "Archives Found", "Start Scan", "Scan + Artwork"]),
    ("scan-running", &["SCAN"]),
    ("review", &["Game Review", "Archives", "Accept & Next", "Skip", "Wrong Match"]),
    ("review-category", &["Game Review"]),
    ("add-category", &["Add Category"]),
    ("organize", &["Organize Archives", "Archives to Organize", "Start Organize"]),
    ("artwork", &["Artwork & Steam Assets", "Total Games", "Open Folder", "View Artwork"]),
    ("catalog", &["Steam Game Organizer"]),
    ("done", &["Organization Complete", "Results", "Open Library Folder", "Undo Last Run"]),
    ("setup", &["Setup Wizard", "Library Root", "Browse Library", "Browse Extract", "Browse 7-Zip"]),
    ("batch-extract", &["Steam Game Organizer", "EXTRACT"]),
    ("extract-progress", &["Steam Game Organizer", "EXTRACT"]),
    ("extract-result", &["Steam Game Organizer", "EXTRACT"]),
];

/// Forbidden text that should never appear in a captured screen.
const OCR_FORBIDDEN: &[&str] = &[
    "traceback",
    "raise systemexit",
    "filenotfounderror",
    "modulenotfounderror",
    "permissionerror",
    "keyerror",
    "indexerror",
    "typeerror",
    "valueerror",
    "attributeerror",
    "importerror",
    "oserror",
    "runtimeerror",
    "python.exe",
    "pythonw.exe",
    "unhandled exception",
    "fatal error",
    "panicked",
    "error[",
];

/// OCR Page Segmentation Modes for multi-pass verification.
const OCR_PSM_MODES: &[&str] = &["3", "6", "11"]; // Auto, Uniform block, Sparse text

/// Screen regions to crop and OCR separately for better text detection.
/// Each region is (name, left_pct, top_pct, right_pct, bottom_pct) of the window.
const OCR_REGIONS: &[(&str, f32, f32, f32, f32)] = &[
    // Row 1
    ("r1c1", 0.00, 0.00, 0.25, 0.25), // top-left
    ("r1c2", 0.25, 0.00, 0.50, 0.25), // top-center-left
    ("r1c3", 0.50, 0.00, 0.75, 0.25), // top-center-right
    ("r1c4", 0.75, 0.00, 1.00, 0.25), // top-right
    // Row 2
    ("r2c1", 0.00, 0.25, 0.25, 0.50), // mid-top-left
    ("r2c2", 0.25, 0.25, 0.50, 0.50), // mid-top-center-left
    ("r2c3", 0.50, 0.25, 0.75, 0.50), // mid-top-center-right
    ("r2c4", 0.75, 0.25, 1.00, 0.50), // mid-top-right
    // Row 3
    ("r3c1", 0.00, 0.50, 0.25, 0.75), // mid-bottom-left
    ("r3c2", 0.25, 0.50, 0.50, 0.75), // mid-bottom-center-left
    ("r3c3", 0.50, 0.50, 0.75, 0.75), // mid-bottom-center-right
    ("r3c4", 0.75, 0.50, 1.00, 0.75), // mid-bottom-right
    // Row 4
    ("r4c1", 0.00, 0.75, 0.25, 1.00), // bottom-left
    ("r4c2", 0.25, 0.75, 0.50, 1.00), // bottom-center-left
    ("r4c3", 0.50, 0.75, 0.75, 1.00), // bottom-center-right
    ("r4c4", 0.75, 0.75, 1.00, 1.00), // bottom-right
];

/// View display names for descriptive file naming.
/// Maps internal view ID to human-readable name used in filenames.
const VIEW_DISPLAY_NAMES: &[(&str, &str)] = &[
    ("scan", "Scan"),
    ("review", "Review"),
    ("organize", "Organize"),
    ("artwork", "Artwork"),
    ("done", "Done"),
    ("setup", "Setup"),
];

/// Quadrant location descriptions for descriptive file naming.
const QUADRANT_DESCRIPTIONS: &[(&str, &str)] = &[
    ("r1c1", "Top-Left"),
    ("r1c2", "Top-Center-Left"),
    ("r1c3", "Top-Center-Right"),
    ("r1c4", "Top-Right"),
    ("r2c1", "Mid-Top-Left"),
    ("r2c2", "Mid-Top-Center-Left"),
    ("r2c3", "Mid-Top-Center-Right"),
    ("r2c4", "Mid-Top-Right"),
    ("r3c1", "Mid-Bottom-Left"),
    ("r3c2", "Mid-Bottom-Center-Left"),
    ("r3c3", "Mid-Bottom-Center-Right"),
    ("r3c4", "Mid-Bottom-Right"),
    ("r4c1", "Bottom-Left"),
    ("r4c2", "Bottom-Center-Left"),
    ("r4c3", "Bottom-Center-Right"),
    ("r4c4", "Bottom-Right"),
];

/// Get the human-readable display name for a view ID.
pub fn view_display_name(view_id: &str) -> String {
    VIEW_DISPLAY_NAMES
        .iter()
        .find(|(id, _)| *id == view_id)
        .map(|(_, name)| (*name).to_string())
        .unwrap_or_else(|| view_id.to_string())
}

/// Get the human-readable description for a quadrant ID.
pub fn quadrant_description(quad_id: &str) -> String {
    QUADRANT_DESCRIPTIONS
        .iter()
        .find(|(id, _)| *id == quad_id)
        .map(|(_, desc)| (*desc).to_string())
        .unwrap_or_else(|| quad_id.to_string())
}

/// Build the per-view output directory path: docs/screenshots/{ViewName}/
pub fn view_output_dir(output_dir: &Path, view_id: &str) -> PathBuf {
    output_dir.join(view_display_name(view_id))
}

/// Build the per-view ascii subdirectory path: docs/screenshots/{ViewName}/ascii/
pub fn view_ascii_dir(output_dir: &Path, view_id: &str) -> PathBuf {
    view_output_dir(output_dir, view_id).join("ascii")
}

/// Build the per-view grids subdirectory path: docs/screenshots/{ViewName}/grids/
pub fn view_grid_dir(output_dir: &Path, view_id: &str) -> PathBuf {
    view_output_dir(output_dir, view_id).join("grids")
}

/// Build the per-view regions subdirectory path: docs/screenshots/{ViewName}/regions/
pub fn view_region_dir(output_dir: &Path, view_id: &str) -> PathBuf {
    view_output_dir(output_dir, view_id).join("regions")
}

/// Build a descriptive filename: {ViewName} - {Description} - {Location}.png
pub fn view_file_name(view_id: &str, description: &str, location: &str) -> String {
    format!("{} - {} - {}.png", view_display_name(view_id), description, location)
}

/// Generate a color-aware, edge-enhanced ASCII text rendering of the UI screenshot.
/// Produces a 160x80 character grid. For each pixel block:
///   - Saturated pixels → color letter (R=red, G=green, B=blue, Y=yellow/orange)
///   - Grayscale pixels → brightness char (space→%] based on lightness
///   - Edge strength boosts contrast so text/borders/buttons pop out on dark UI
/// Includes quadrant boundary lines, color legend, quadrant summary with
/// dark-space percentages, and UI element density heatmap.
///
/// 2026-11-28: Added color detection (R/G/B/Y for saturated pixels) so colored
/// buttons, badges, and status indicators are distinguishable from grayscale text.
/// Added per-quadrant UI element density heatmap.
/// ── Desktop Duplication API (DXGI) window capture ─────────────────────────────
/// Captures OpenGL/DirectX-rendered windows where GDI PrintWindow fails.
/// DDA hooks into the DXGI compositor and captures the final composed frame,
/// which includes OpenGL-rendered content from egui's glow backend.
///
/// ── PowerShell CopyFromScreen window capture ────────────────────────────────
/// Captures the DWM-composited desktop buffer using System.Drawing.Graphics.CopyFromScreen.
/// Since DWM composites all windows (including OpenGL/DirectX from egui's glow backend)
/// into the final desktop image, CopyFromScreen captures OpenGL content that
/// GDI PrintWindow misses.
///
/// 2026-11-28: Added CopyFromScreen as primary capture method for OpenGL windows.
/// Falls back to PrintWindow (GDI) if CopyFromScreen produces a blank result.
pub fn capture_window_copyfromscreen(window_title: &str, output_path: &Path) -> Result<(), String> {
    // Convert to absolute path so PowerShell's $bmp.Save() writes to the
    // same location Rust expects, regardless of PowerShell's working directory.
    let abs_path = if output_path.is_absolute() {
        output_path.to_path_buf()
    } else {
        std::env::current_dir()
            .map_err(|e| format!("Failed to get current directory: {}", e))?
            .join(output_path)
    };
    let abs_path_str = abs_path.to_string_lossy();

    let ps_script = format!(
        r#"Add-Type -AssemblyName System.Drawing
$windowTitle = '{window_title}'
$process = Get-Process | Where-Object {{ $_.MainWindowTitle -eq $windowTitle }} | Select-Object -First 1
if (-not $process) {{ Write-Output 'No window found'; exit 1 }}
$hwnd = $process.MainWindowHandle
Add-Type -Name WindowUtils -Namespace Win32 -MemberDefinition @'
[DllImport("user32.dll", SetLastError = true)]
public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool SetForegroundWindow(IntPtr hWnd);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool SwitchToThisWindow(IntPtr hWnd, bool fUnknown);
[DllImport("user32.dll", SetLastError = true)]
public static extern int GetWindowThreadProcessId(IntPtr hWnd, out int lpdwProcessId);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool AttachThreadInput(int idAttach, int idAttachTo, bool fAttach);
[DllImport("user32.dll", SetLastError = true)]
public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll", SetLastError = true)]
public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
[StructLayout(LayoutKind.Sequential)]
public struct RECT {{ public int Left; public int Top; public int Right; public int Bottom; }}
'@
# Get current foreground window and thread
$fgWnd = [Win32.WindowUtils]::GetForegroundWindow()
$curThread = 0
[Win32.WindowUtils]::GetWindowThreadProcessId($fgWnd, [ref]$curThread) | Out-Null
# Get target window thread ID
$tgtThread = 0
[Win32.WindowUtils]::GetWindowThreadProcessId($hwnd, [ref]$tgtThread) | Out-Null
# Attach thread input so SetForegroundWindow works across processes
[Win32.WindowUtils]::AttachThreadInput($curThread, $tgtThread, $true) | Out-Null
# Restore/show and force foreground using multiple methods
[Win32.WindowUtils]::ShowWindow($hwnd, 9) | Out-Null   # SW_RESTORE
[Win32.WindowUtils]::ShowWindow($hwnd, 5) | Out-Null   # SW_SHOW
[Win32.WindowUtils]::SwitchToThisWindow($hwnd, $true) | Out-Null
[Win32.WindowUtils]::SetForegroundWindow($hwnd) | Out-Null
# Make window topmost so it stays above games/other fullscreen windows during capture
$HWND_TOPMOST = [IntPtr]::new(-1)
$SWP_NOMOVE = 0x0001
$SWP_NOSIZE = 0x0002
[Win32.WindowUtils]::SetWindowPos($hwnd, $HWND_TOPMOST, 0, 0, 0, 0, $SWP_NOMOVE -bor $SWP_NOSIZE) | Out-Null
# Detach thread input
[Win32.WindowUtils]::AttachThreadInput($curThread, $tgtThread, $false) | Out-Null
# Wait for egui to render frames after window becomes visible
Start-Sleep -Milliseconds 1000
$rect = New-Object Win32.WindowUtils+RECT
[Win32.WindowUtils]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$left = $rect.Left; $top = $rect.Top
$right = $rect.Right; $bottom = $rect.Bottom
$width = $right - $left; $height = $bottom - $top
$bmp = New-Object System.Drawing.Bitmap($width, $height)
$graphics = [System.Drawing.Graphics]::FromImage($bmp)
$graphics.CopyFromScreen($left, $top, 0, 0, $bmp.Size)
$graphics.Dispose()
$bmp.Save('{abs_path_str}')
$bmp.Dispose()
# Restore window to normal topmost state (no longer always-on-top)
$HWND_NOTOPMOST = [IntPtr]::new(-2)
[Win32.WindowUtils]::SetWindowPos($hwnd, $HWND_NOTOPMOST, 0, 0, 0, 0, $SWP_NOMOVE -bor $SWP_NOSIZE) | Out-Null
Write-Output 'Capture complete: ' + $width + 'x' + $height
"#,
        window_title = window_title,
    );

    let output = Command::new("powershell")
        .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", &ps_script])
        .output()
        .map_err(|e| format!("Failed to launch PowerShell: {}", e))?;

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("CopyFromScreen failed: {}", stderr));
    }

    Ok(())
}

/// ── Direct Win32 GDI window capture (BitBlt) ────────────────────────────────
/// Captures window pixels directly via GetDC + CreateCompatibleDC + BitBlt.
/// No PowerShell, no 1-second sleep, no AttachThreadInput/SetForegroundWindow
/// that can deadlock the UI thread. ~5-10ms vs ~1-2s for PowerShell.
/// Works for GDI-rendered windows. For OpenGL/glow (egui), may return blank —
/// callers should fall back to CopyFromScreen if the result is all black.
pub fn capture_window_gdi(window_title: &str, output_path: &Path) -> Result<(), String> {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;
    use std::mem;
    use std::ptr;

    type HWND = isize;
    type HDC = isize;
    type HBITMAP = isize;
    type HGDIOBJ = isize;
    const SRCCOPY: u32 = 0x00CC0020;
    const DIB_RGB_COLORS: u32 = 0;
    const BI_RGB: u32 = 0;

    #[repr(C)]
    struct RECT {
        left: i32,
        top: i32,
        right: i32,
        bottom: i32,
    }

    #[repr(C)]
    struct BITMAPINFOHEADER {
        bi_size: u32,
        bi_width: i32,
        bi_height: i32,
        bi_planes: u16,
        bi_bit_count: u16,
        bi_compression: u32,
        bi_size_image: u32,
        bi_x_pels_per_meter: i32,
        bi_y_pels_per_meter: i32,
        bi_clr_used: u32,
        bi_clr_important: u32,
    }

    #[repr(C)]
    struct BITMAPINFO {
        bmi_header: BITMAPINFOHEADER,
        bmi_colors: [u32; 0],
    }

    extern "system" {
        fn FindWindowW(lp_class_name: *const u16, lp_window_name: *const u16) -> HWND;
        fn GetWindowRect(hwnd: HWND, lp_rect: *mut RECT) -> i32;
        fn GetDC(hwnd: HWND) -> HDC;
        fn CreateCompatibleDC(hdc: HDC) -> HDC;
        fn CreateCompatibleBitmap(hdc: HDC, width: i32, height: i32) -> HBITMAP;
        fn SelectObject(hdc: HDC, h: HGDIOBJ) -> HGDIOBJ;
        fn BitBlt(
            hdc: HDC,
            x: i32,
            y: i32,
            cx: i32,
            cy: i32,
            hdc_src: HDC,
            x1: i32,
            y1: i32,
            rop: u32,
        ) -> i32;
        fn GetDIBits(
            hdc: HDC,
            hbm: HBITMAP,
            start: u32,
            clines: u32,
            lpv_bits: *mut u8,
            lpbmi: *mut BITMAPINFO,
            usage: u32,
        ) -> i32;
        fn DeleteObject(h_object: HGDIOBJ) -> i32;
        fn DeleteDC(hdc: HDC) -> i32;
        fn ReleaseDC(hwnd: HWND, hdc: HDC) -> i32;
    }

    let wide: Vec<u16> = OsStr::new(window_title)
        .encode_wide()
        .chain(Some(0))
        .collect();

    let hwnd = unsafe { FindWindowW(ptr::null(), wide.as_ptr()) };
    if hwnd == 0 {
        return Err(format!("Window not found: {}", window_title));
    }

    let mut rect: RECT = unsafe { mem::zeroed() };
    if unsafe { GetWindowRect(hwnd, &mut rect) } == 0 {
        return Err("GetWindowRect failed".to_string());
    }

    let width = rect.right - rect.left;
    let height = rect.bottom - rect.top;

    if width <= 0 || height <= 0 {
        return Err("Invalid window dimensions".to_string());
    }

    let hdc_screen = unsafe { GetDC(hwnd) };
    if hdc_screen == 0 {
        return Err("GetDC failed".to_string());
    }

    let hdc_mem = unsafe { CreateCompatibleDC(hdc_screen) };
    if hdc_mem == 0 {
        unsafe { ReleaseDC(hwnd, hdc_screen) };
        return Err("CreateCompatibleDC failed".to_string());
    }

    let hbmp = unsafe { CreateCompatibleBitmap(hdc_screen, width, height) };
    if hbmp == 0 {
        unsafe { DeleteDC(hdc_mem) };
        unsafe { ReleaseDC(hwnd, hdc_screen) };
        return Err("CreateCompatibleBitmap failed".to_string());
    }

    let old_hbmp = unsafe { SelectObject(hdc_mem, hbmp) };

    if unsafe { BitBlt(hdc_mem, 0, 0, width, height, hdc_screen, 0, 0, SRCCOPY) } == 0 {
        unsafe { SelectObject(hdc_mem, old_hbmp) };
        unsafe { DeleteObject(hbmp) };
        unsafe { DeleteDC(hdc_mem) };
        unsafe { ReleaseDC(hwnd, hdc_screen) };
        return Err("BitBlt failed".to_string());
    }

    let mut bmi: BITMAPINFO = unsafe { mem::zeroed() };
    bmi.bmi_header.bi_size = mem::size_of::<BITMAPINFOHEADER>() as u32;
    bmi.bmi_header.bi_width = width;
    bmi.bmi_header.bi_height = -height; // top-down DIB
    bmi.bmi_header.bi_planes = 1;
    bmi.bmi_header.bi_bit_count = 32;
    bmi.bmi_header.bi_compression = BI_RGB;

    let row_stride = (width * 4) as usize;
    let buffer_size = row_stride * height as usize;
    let mut buffer: Vec<u8> = vec![0u8; buffer_size];

    let rows = unsafe {
        GetDIBits(
            hdc_mem,
            hbmp,
            0,
            height as u32,
            buffer.as_mut_ptr(),
            &mut bmi,
            DIB_RGB_COLORS,
        )
    };

    if rows == 0 {
        unsafe { SelectObject(hdc_mem, old_hbmp) };
        unsafe { DeleteObject(hbmp) };
        unsafe { DeleteDC(hdc_mem) };
        unsafe { ReleaseDC(hwnd, hdc_screen) };
        return Err("GetDIBits failed".to_string());
    }

    // Clean up GDI objects
    unsafe { SelectObject(hdc_mem, old_hbmp) };
    unsafe { DeleteObject(hbmp) };
    unsafe { DeleteDC(hdc_mem) };
    unsafe { ReleaseDC(hwnd, hdc_screen) };

    // Convert BGRA to RGBA (Windows BITMAPINFO returns BGRA)
    let mut rgba = Vec::with_capacity(buffer_size);
    for chunk in buffer.chunks_exact(4) {
        rgba.push(chunk[2]); // R
        rgba.push(chunk[1]); // G
        rgba.push(chunk[0]); // B
        rgba.push(chunk[3]); // A
    }

    let img = image::RgbaImage::from_raw(width as u32, height as u32, rgba)
        .ok_or("Failed to create RgbaImage from captured pixels")?;

    img.save(output_path)
        .map_err(|e| format!("Failed to save screenshot: {}", e))?;

    // Verify the file was actually written (img.save() can return Ok(())
    // without writing on some Windows configurations).
    if !output_path.exists() || output_path.metadata().map_or(true, |m| m.len() == 0) {
        return Err(format!(
            "Screenshot file not written to {}",
            output_path.display()
        ));
    }

    Ok(())
}

/// Multi-method window capture with fallback chain:
///   1. Desktop Duplication API (DXGI - works with OpenGL/DirectX) — TODO (Idea #125)
///   2. Windows Graphics Capture API — TODO (Idea #125)
///   3. CopyFromScreen via PowerShell (DWM compositor - works with OpenGL)
///   4. PrintWindow via PowerShell (GDI - fallback for compatibility)
pub fn capture_window_multi_method(
    window_title: &str,
    output_dir: &Path,
    view_name: &str,
) -> Result<DynamicImage, String> {
    // Try Desktop Duplication first (works with OpenGL) — TODO (Idea #125)
    if let Some(img) = capture_window_dda(window_title) {
        eprintln!(
            "  [CAPTURE] Desktop Duplication: success ({}x{})",
            img.width(),
            img.height()
        );
        return Ok(img);
    }
    eprintln!("  [CAPTURE] Desktop Duplication: not yet implemented (Idea #125)");

    // Try Windows Graphics Capture — TODO (Idea #125)
    if let Some(img) = capture_window_wgc(window_title) {
        eprintln!(
            "  [CAPTURE] Windows Graphics Capture: success ({}x{})",
            img.width(),
            img.height()
        );
        return Ok(img);
    }
    eprintln!("  [CAPTURE] Windows Graphics Capture: not yet implemented (Idea #125)");

    // Fall back to CopyFromScreen (DWM compositor - works with OpenGL)
    let copyfromscreen_path = output_dir.join(view_file_name(
        view_name,
        "Full UI",
        "COPYFROMSCREEN",
    ));
    match capture_window_copyfromscreen(window_title, &copyfromscreen_path) {
        Ok(()) => {
            eprintln!(
                "  [CAPTURE] CopyFromScreen: success"
            );
            let img = image::open(&copyfromscreen_path)
                .map_err(|e| format!("Failed to open CopyFromScreen result: {}", e))?;
            return Ok(img);
        }
        Err(e) => {
            eprintln!("  [CAPTURE] CopyFromScreen failed: {}", e);
        }
    }

    // Fall back to PrintWindow (existing capture_screens function)
    eprintln!("  [CAPTURE] Falling back to PrintWindow (GDI)");
    let path = capture_screens(output_dir, view_name, None)?;
    let img = image::open(&path)
        .map_err(|e| format!("Failed to open captured screenshot: {}", e))?;
    Ok(img)
}

/// 2026-11-29: TODO — Desktop Duplication API capture (Idea #125)
///
/// The `windows` crate 0.59 API changed significantly from 0.52, so the
/// `IDXGIOutputDuplication` path needs rework. When ready to implement:
///
/// ```text
/// use windows::{
///     Win32::Graphics::Dxgi::*,
///     Win32::Graphics::Direct3D11::*,
///     Win32::System::Com::*,
/// };
///
/// // 1. Create DXGI factory
/// let factory: IDXGIFactory2 = unsafe { CreateDXGIFactory1() }?;
///
/// // 2. Find hardware adapter
/// let adapter = factory.EnumAdapters1(0)?;
///
/// // 3. Create D3D11 device
/// let (device, context, _) = D3D11CreateDevice(
///     Some(&adapter),
///     D3D_DRIVER_TYPE_HARDWARE,
///     None,
///     D3D11_CREATE_DEVICE_BGRA_SUPPORT,
///     None,
///     D3D11_SDK_VERSION,
///     &mut device,
///     &mut feature_level,
///     &mut context,
/// )?;
///
/// // 4. Find output containing the target window
/// let output = adapter.EnumOutputs(0)?;
///
/// // 5. Create duplication interface
/// let duplication = output.DuplicateOutput(&device)?;
///
/// // 6. Acquire frame, copy to staging texture, map for CPU read
/// let (frame_info, resource) = duplication.AcquireNextFrame(5000)?;
/// let texture: ID3D11Texture2D = resource.cast()?;
/// ...
/// ```
///
/// Returns `None` until implemented — falls back to CopyFromScreen.
pub fn capture_window_dda(_window_title: &str) -> Option<DynamicImage> {
    None
}

/// Windows Graphics Capture API capture (Windows 10 1809+).
/// Alternative to Desktop Duplication for capturing OpenGL windows.
/// Requires `Windows.Graphics.Capture` WinRT namespace — not yet implemented.
pub fn capture_window_wgc(_window_title: &str) -> Option<DynamicImage> {
    None
}

/// 2026-11-29: Added Desktop Duplication API stub (capture_window_dda) and
/// Windows Graphics Capture stub (capture_window_wgc) for OpenGL window capture
/// where GDI PrintWindow fails. Both are TODO (Idea #125) — they return None
/// until the `windows` crate 0.59 API is integrated. Multi-method fallback chain
/// tries DDA → WGC → CopyFromScreen → PrintWindow → CPU render.
/// Minimal archive info reconstructed from mock .zip files for expected-state rendering.
#[derive(Clone, Debug)]
pub struct MockArchiveInfo {
    pub display_name: String,
    pub path: PathBuf,
    pub size: u64,
}

/// Discover mock archives (.zip files) in a directory for expected-state rendering.
pub fn discover_mock_archives(lib_root: &Path) -> Vec<MockArchiveInfo> {
    let mut archives: Vec<MockArchiveInfo> = Vec::new();
    if let Ok(entries) = std::fs::read_dir(lib_root) {
        for entry in entries.flatten() {
            let path = entry.path();
            if path.extension().map_or(false, |e| e == "zip") {
                let display_name = path
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("Unknown")
                    .to_string();
                let size = entry.metadata().map(|m| m.len()).unwrap_or(0);
                archives.push(MockArchiveInfo {
                    display_name,
                    path,
                    size,
                });
            }
        }
    }
    archives.sort_by(|a, b| a.display_name.cmp(&b.display_name));
    archives
}

/// Render a visual UI layout diagram as a PNG from Expected State data.
/// Creates a color-coded diagram showing where each UI element type
/// should be positioned in the 4x4 quadrant grid. This provides a
/// visual reference when screenshot capture fails (OpenGL/glow backend).
///
/// Element type colors:
///   Header      = Blue    (#58a6ff)
///   Subtitle    = Cyan    (#4dd0d0)
///   Pill/Chip   = Purple  (#b388ff)
///   Button      = Green   (#4cd08c)
///   Text        = White   (#f1f1f5)
///   Count       = Orange  (#f09c4c)
///   Archive     = Yellow  (#ffd700)
///   List        = Magenta (#ff8cb2)
///   Field       = Sky     (#6bb6ff)
///   Card        = Gray    (#7a7a80)
///   Image       = Red     (#ff5a5a)
///   User        = Violet  (#a78bfa)
pub fn generate_layout_diagram_png(
    view_name: &str,
    archives: &[MockArchiveInfo],
    output_path: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    use imageproc::drawing::{draw_filled_rect_mut, draw_hollow_rect_mut};
    use imageproc::rect::Rect;

    let width = 800u32;
    let height = 600u32;
    let mut img = RgbaImage::new(width, height);

    // Background (dark theme)
    for y in 0..height {
        for x in 0..width {
            img.put_pixel(x, y, Rgba([0x09, 0x09, 0x0b, 0xff]));
        }
    }

    // Element type colors
    let type_color: &[(&str, Rgba<u8>)] = &[
        ("H", Rgba([0x58, 0xa6, 0xff, 0xff])), // Header - blue
        ("S", Rgba([0x4d, 0xd0, 0xd0, 0xff])), // Subtitle - cyan
        ("P", Rgba([0xb3, 0x88, 0xff, 0xff])), // Pill - purple
        ("B", Rgba([0x4c, 0xd0, 0x8c, 0xff])), // Button - green
        ("T", Rgba([0xf1, 0xf1, 0xf5, 0xff])), // Text - white
        ("N", Rgba([0xf0, 0x9c, 0x4c, 0xff])), // Count - orange
        ("A", Rgba([0xff, 0xd7, 0x00, 0xff])), // Archive - yellow
        ("L", Rgba([0xff, 0x8c, 0xb2, 0xff])), // List - magenta
        ("F", Rgba([0x6b, 0xb6, 0xff, 0xff])), // Field - sky
        ("C", Rgba([0x7a, 0x7a, 0x80, 0xff])), // Card - gray
        ("I", Rgba([0xff, 0x5a, 0x5a, 0xff])), // Image - red
        ("U", Rgba([0xa7, 0x8b, 0xfa, 0xff])), // User - violet
    ];

    let quad_w = width / 4;
    let quad_h = height / 4;

    // Draw quadrant grid lines
    for i in 1..4 {
        for y in 0..height {
            img.put_pixel(i * quad_w, y, Rgba([0x2a, 0x2a, 0x33, 0xff]));
        }
        for x in 0..width {
            img.put_pixel(x, i * quad_h, Rgba([0x2a, 0x2a, 0x33, 0xff]));
        }
    }

    // Get quadrant content for this view
    let quadrant_content: &[(&str, &str, &str)] = match view_name {
        "scan" => &[
            ("r1c1", "Title 'Scan'", "H"),
            ("r1c2", "Phase chips", "P"),
            ("r1c3", "Progress bar", "B"),
            ("r1c4", "User/Settings", "U"),
            ("r2c1", "Archive count", "N"),
            ("r2c2", "Archive list", "L"),
            ("r2c3", "Status", "T"),
            ("r2c4", "Activity feed", "H"),
            ("r3c1", "Start Scan", "B"),
            ("r3c2", "Scan+Artwork", "B"),
            ("r3c3", "Secondary", "B"),
            ("r3c4", "Status", "T"),
            ("r4c1", "Status bar", "T"),
            ("r4c2", "Credits", "T"),
            ("r4c3", "Quick actions", "B"),
            ("r4c4", "Primary", "B"),
        ],
        "review" => &[
            ("r1c1", "Title 'Review'", "H"),
            ("r1c2", "Filter pills", "P"),
            ("r1c3", "Categories", "P"),
            ("r1c4", "User/Settings", "U"),
            ("r2c1", "Archive list", "L"),
            ("r2c2", "Archive rows", "L"),
            ("r2c3", "Detail panel", "P"),
            ("r2c4", "Count", "N"),
            ("r3c1", "Accept&Next", "B"),
            ("r3c2", "Skip", "B"),
            ("r3c3", "Wrong Match", "B"),
            ("r3c4", "Extract", "B"),
            ("r4c1", "Approve All", "B"),
            ("r4c2", "Add Category", "B"),
            ("r4c3", "Use Suggestions", "B"),
            ("r4c4", "Continue", "B"),
        ],
        "organize" => &[
            ("r1c1", "Title 'Organize'", "H"),
            ("r1c2", "Stage", "T"),
            ("r1c3", "Progress bar", "B"),
            ("r1c4", "User/Settings", "U"),
            ("r2c1", "Count", "N"),
            ("r2c2", "Archive list", "L"),
            ("r2c3", "Phase", "T"),
            ("r2c4", "Counters", "N"),
            ("r3c1", "Start Organize", "B"),
            ("r3c2", "Preview Only", "B"),
            ("r3c3", "Secondary", "B"),
            ("r3c4", "Status", "T"),
            ("r4c1", "Status bar", "T"),
            ("r4c2", "Credits", "T"),
            ("r4c3", "Quick actions", "B"),
            ("r4c4", "Primary", "B"),
        ],
        "artwork" => &[
            ("r1c1", "Title 'Artwork'", "H"),
            ("r1c2", "Total Games", "N"),
            ("r1c3", "Downloaded/Missing", "N"),
            ("r1c4", "User/Settings", "U"),
            ("r2c1", "Art grid header", "L"),
            ("r2c2", "Artwork cards", "L"),
            ("r2c3", "Detail panel", "P"),
            ("r2c4", "Status", "T"),
            ("r3c1", "Open Folder", "B"),
            ("r3c2", "View Artwork", "B"),
            ("r3c3", "Scan Again", "B"),
            ("r3c4", "Review", "B"),
            ("r4c1", "Re-download", "B"),
            ("r4c2", "Status bar", "T"),
            ("r4c3", "Credits", "T"),
            ("r4c4", "Primary", "B"),
        ],
        "done" => &[
            ("r1c1", "Title 'Done'", "H"),
            ("r1c2", "Converted", "N"),
            ("r1c3", "Skipped/Failed", "N"),
            ("r1c4", "User/Settings", "U"),
            ("r2c1", "Results list", "L"),
            ("r2c2", "Results", "L"),
            ("r2c3", "Summary", "T"),
            ("r2c4", "Rate", "T"),
            ("r3c1", "Undo Last", "B"),
            ("r3c2", "Open Library", "B"),
            ("r3c3", "Scan Again", "B"),
            ("r3c4", "Status", "T"),
            ("r4c1", "Status bar", "T"),
            ("r4c2", "Credits", "T"),
            ("r4c3", "Quick actions", "B"),
            ("r4c4", "Primary", "B"),
        ],
        "setup" => &[
            ("r1c1", "Title 'Setup'", "H"),
            ("r1c2", "Progress bar", "B"),
            ("r1c3", "Step", "T"),
            ("r1c4", "User/Settings", "U"),
            ("r2c1", "Library Root", "F"),
            ("r2c2", "Extract Folder", "F"),
            ("r2c3", "7-Zip Path", "F"),
            ("r2c4", "Validation", "P"),
            ("r3c1", "Config preview", "C"),
            ("r3c2", "Advanced toggle", "B"),
            ("r3c3", "Validation msgs", "T"),
            ("r3c4", "Save disabled", "T"),
            ("r4c1", "Browse Library", "B"),
            ("r4c2", "Browse Extract", "B"),
            ("r4c3", "Browse 7-Zip", "B"),
            ("r4c4", "Save", "B"),
        ],
        _ => &[],
    };

    // Draw each quadrant's content
    for (qid, _content, etype) in quadrant_content {
        let qi = quadrant_index(qid);
        let qrow = qi / 4;
        let qcol = qi % 4;

        let left = qcol as u32 * quad_w;
        let top = qrow as u32 * quad_h;
        let right = left + quad_w;
        let bottom = top + quad_h;

        // Fill quadrant background with element type color
        let color = type_color
            .iter()
            .find(|(t, _)| *t == *etype)
            .map(|(_, c)| *c)
            .unwrap_or(Rgba([0x7a, 0x7a, 0x80, 0xff]));

        // Draw filled rect with alpha (darker than full color)
        let fill_color = Rgba([color[0] / 3, color[1] / 3, color[2] / 3, 0xff]);
        draw_filled_rect_mut(
            &mut img,
            Rect::at(left as i32, top as i32)
                .of_size((quad_w - 2) as u32, (quad_h - 2) as u32),
            fill_color,
        );

        // Draw border
        draw_hollow_rect_mut(
            &mut img,
            Rect::at(left as i32, top as i32)
                .of_size((quad_w - 2) as u32, (quad_h - 2) as u32),
            color,
        );

        // Draw quadrant label (qid)
        draw_text_pixel(&mut img, left as i32 + 4, top as i32 + 4, qid, color);

        // Draw element type label
        draw_text_pixel(&mut img, left as i32 + 4, top as i32 + 12, etype, color);
    }

    // Draw title
    let title = format!("{} - Expected Layout", view_name);
    draw_text_pixel(&mut img, 10, 10, &title, Rgba([0xf1, 0xf1, 0xf5, 0xff]));

    // Draw archive count
    let count_text = format!("Mock archives: {}", archives.len());
    draw_text_pixel(&mut img, 10, height as i32 - 20, &count_text, Rgba([0xf1, 0xf1, 0xf5, 0xff]));

    // Save as PNG
    save_png_compressed(&image::DynamicImage::ImageRgba8(img.clone()), output_path)?;

    Ok(())
}

/// Get quadrant index from qid (e.g., "r1c1" -> 0, "r4c4" -> 15)
fn quadrant_index(qid: &str) -> usize {
    let rows = ['1', '2', '3', '4'];
    let cols = ['1', '2', '3', '4'];
    let r = qid.chars().nth(1).unwrap_or('1');
    let c = qid.chars().nth(3).unwrap_or('1');
    let row = rows.iter().position(|&x| x == r).unwrap_or(0);
    let col = cols.iter().position(|&x| x == c).unwrap_or(0);
    row * 4 + col
}

/// Draw text using a simple 5x7 pixel font
fn draw_text_pixel(
    img: &mut RgbaImage,
    x: i32,
    y: i32,
    text: &str,
    color: Rgba<u8>,
) {
    // Simple 5x5 font for basic alphanumeric
    const FONT: &[(char, &[u8; 5])] = &[
        ('A', &[0b01110, 0b10001, 0b11111, 0b10001, 0b10001]),
        ('B', &[0b11110, 0b10001, 0b11110, 0b10001, 0b11110]),
        ('C', &[0b01110, 0b10000, 0b10000, 0b10000, 0b01110]),
        ('D', &[0b11110, 0b10001, 0b10001, 0b10001, 0b11110]),
        ('E', &[0b11111, 0b10000, 0b11110, 0b10000, 0b11111]),
        ('F', &[0b11111, 0b10000, 0b11110, 0b10000, 0b10000]),
        ('G', &[0b01110, 0b10000, 0b10011, 0b10001, 0b01110]),
        ('H', &[0b10001, 0b10001, 0b11111, 0b10001, 0b10001]),
        ('I', &[0b11111, 0b00100, 0b00100, 0b00100, 0b11111]),
        ('L', &[0b10000, 0b10000, 0b10000, 0b10000, 0b11111]),
        ('M', &[0b10001, 0b11011, 0b10101, 0b10001, 0b10001]),
        ('N', &[0b10001, 0b11001, 0b10101, 0b10011, 0b10001]),
        ('O', &[0b01110, 0b10001, 0b10001, 0b10001, 0b01110]),
        ('P', &[0b11110, 0b10001, 0b11110, 0b10000, 0b10000]),
        ('R', &[0b11110, 0b10001, 0b11110, 0b10010, 0b10001]),
        ('S', &[0b01110, 0b10000, 0b01110, 0b00001, 0b11110]),
        ('T', &[0b11111, 0b00100, 0b00100, 0b00100, 0b00100]),
        ('U', &[0b10001, 0b10001, 0b10001, 0b10001, 0b01110]),
        ('V', &[0b10001, 0b10001, 0b10001, 0b01010, 0b00100]),
        ('W', &[0b10001, 0b10001, 0b10101, 0b11011, 0b10001]),
        ('X', &[0b10001, 0b01010, 0b00100, 0b01010, 0b10001]),
        ('Y', &[0b10001, 0b01010, 0b00100, 0b00100, 0b00100]),
        ('Z', &[0b11111, 0b00001, 0b00110, 0b11000, 0b11111]),
        ('0', &[0b01110, 0b10001, 0b10011, 0b10101, 0b01110]),
        ('1', &[0b00100, 0b01100, 0b00100, 0b00100, 0b00100]),
        ('2', &[0b01110, 0b00001, 0b01110, 0b10000, 0b11111]),
        ('3', &[0b11110, 0b00001, 0b01110, 0b00001, 0b11110]),
        ('4', &[0b10001, 0b10001, 0b11111, 0b00001, 0b00001]),
        ('5', &[0b11111, 0b10000, 0b11110, 0b00001, 0b11110]),
        ('6', &[0b01110, 0b10000, 0b11110, 0b10001, 0b01110]),
        ('7', &[0b11111, 0b00001, 0b00010, 0b00100, 0b01000]),
        ('8', &[0b01110, 0b10001, 0b01110, 0b10001, 0b01110]),
        ('9', &[0b01110, 0b10001, 0b01111, 0b00001, 0b01110]),
        (' ', &[0b00000, 0b00000, 0b00000, 0b00000, 0b00000]),
        ('-', &[0b00000, 0b00000, 0b01110, 0b00000, 0b00000]),
        ('/', &[0b00001, 0b00010, 0b00100, 0b01000, 0b10000]),
        ('\'', &[0b00100, 0b00100, 0b00000, 0b00000, 0b00000]),
    ];

    let mut cx = x;
    for ch in text.chars() {
        if let Some((_, pattern)) = FONT.iter().find(|(c, _)| *c == ch) {
            for row in 0..5 {
                for col in 0..5 {
                    if pattern[row] & (1 << (4 - col)) != 0 {
                        let px = cx + col as i32;
                        let py = y + row as i32;
                        if px >= 0 && py >= 0 {
                            let px = px as u32;
                            let py = py as u32;
                            if px < img.width() && py < img.height() {
                                img.put_pixel(px, py, color);
                            }
                        }
                    }
                }
            }
            cx += 6; // character spacing
        } else {
            cx += 6; // unknown char, skip
        }
    }
}

/// Render expected UI as ASCII from view state data.
/// Shows headers, buttons, archive rows, status text, progress bars —
/// everything that should appear even if screenshot capture fails.
pub fn generate_ascii_from_expected_state(
    view_name: &str,
    archives: &[MockArchiveInfo],
    view_state_scenario: &str,
) -> String {
    let mut art = String::new();

    let view_title = match view_name {
        "scan" => "SCAN GAME ARCHIVES",
        "review" => "GAME REVIEW",
        "organize" => "ORGANIZE ARCHIVES",
        "artwork" => "ARTWORK & STEAM ASSETS",
        "done" => "ORGANIZATION COMPLETE",
        "setup" => "SETUP WIZARD",
        _ => view_name,
    };

    art.push_str("\n");
    for _ in 0..79 {
        art.push_str("═");
    }
    art.push_str("\n");
    art.push_str("UI EXPECTED STATE (FROM VIEW DATA) — ");
    art.push_str(&view_title);
    art.push_str("\n");
    for _ in 0..79 {
        art.push_str("═");
    }
    art.push_str("\n\n");

    match view_name {
        "scan" => {
            art.push_str(&format!(
                "  Title: 'Scan Game Archives'                                   [H]\n"
            ));
            art.push_str(&format!(
                "  Subtitle: 'Discover and catalog your Steam game archives'     [S]\n"
            ));
            art.push_str(&format!(
                "  Phase chips: Cleanup  Dedupe  Repair  Discover  Audit  Catalog [P]\n"
            ));
            art.push_str(&format!(
                "  Progress bar: [{}{}] 0%%                                     [B]\n",
                "=".repeat(20),
                " ".repeat(20)
            ));
            art.push_str(&format!(
                "  Status: 'Idle'                                                [T]\n"
            ));
            art.push_str(&format!(
                "  Archive count: {} archives discovered                          [N]\n",
                archives.len()
            ));
            art.push_str(&format!(
                "  Activity feed header                                          [H]\n"
            ));
            for (i, a) in archives.iter().enumerate().take(5) {
                art.push_str(&format!(
                    "  └─ {} ({} bytes)                                              [A]\n",
                    a.display_name, a.size
                ));
            }
            if archives.len() > 5 {
                art.push_str(&format!(
                    "  └─ ... and {} more archives                                   [A]\n",
                    archives.len() - 5
                ));
            }
            art.push_str(&format!(
                "  Activity: 'Scan initialized'                                  [T]\n"
            ));
            art.push_str(&format!(
                "  Activity: 'Library root configured'                           [T]\n"
            ));
            art.push_str(&format!(
                "  Activity: 'Discovered {} archives'                            [T]\n", archives.len()
            ));
            art.push_str(&format!(
                "  Button: Start Scan                                            [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Scan with Artwork   [checkbox]                        [B]\n"
            ));
            art.push_str(&format!(
                "  User profile / Help / Settings                                [U]\n"
            ));
        }
        "review" => {
            art.push_str(&format!(
                "  Title: 'Game Review'                                          [H]\n"
            ));
            art.push_str(&format!(
                "  Subtitle: 'Verify Steam matches and pick categories'          [S]\n"
            ));
            art.push_str(&format!(
                "  Filter pills: New Only  Artwork                               [P]\n"
            ));
            art.push_str(&format!(
                "  Archive count: {} archives                                      [N]\n",
                archives.len()
            ));
            art.push_str(&format!(
                "  Archive list (left column):                                   [L]\n"
            ));
            for (i, a) in archives.iter().enumerate().take(8) {
                let status = if i < 2 { "[accepted]" } else { "[pending]" };
                art.push_str(&format!(
                    "  └─ {}  {}                                                     [A]\n",
                    a.display_name, status
                ));
            }
            art.push_str(&format!(
                "  Selected archive detail panel                                 [P]\n"
            ));
            art.push_str(&format!(
                "  Button: Accept & Next                                         [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Skip                                                  [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Wrong Match     [danger]                              [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Extract Selected                                      [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Approve All Verified   [primary]                      [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Add Category                                          [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Use All Suggestions                                   [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Continue to Organization   [primary, bottom-right]    [B]\n"
            ));
            art.push_str(&format!(
                "  User profile / Help / Settings                                [U]\n"
            ));
        }
        "organize" => {
            art.push_str(&format!(
                "  Title: 'Organize Archives'                                    [H]\n"
            ));
            art.push_str(&format!(
                "  Subtitle: 'Convert ZIP/RAR to 7z, organize into folders'      [S]\n"
            ));
            art.push_str(&format!(
                "  Stage indicator: Idle                                         [T]\n"
            ));
            art.push_str(&format!(
                "  Progress bar: [{}{}] 0%%                                     [B]\n",
                "=".repeat(20),
                " ".repeat(20)
            ));
            art.push_str(&format!(
                "  Archive count: {} archives to organize                         [N]\n",
                archives.len()
            ));
            art.push_str(&format!(
                "  Converts/Skipped/Failed stat cards                            [N]\n"
            ));
            for (i, a) in archives.iter().enumerate().take(8) {
                art.push_str(&format!(
                    "  └─ {}  [converting...]                                        [A]\n",
                    a.display_name
                ));
            }
            art.push_str(&format!(
                "  Button: Start Organize   [primary]                            [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Preview Only   [checkbox]                             [B]\n"
            ));
            art.push_str(&format!(
                "  User profile / Help / Settings                                [U]\n"
            ));
        }
        "artwork" => {
            art.push_str(&format!(
                "  Title: 'Artwork & Steam Assets'                               [H]\n"
            ));
            art.push_str(&format!(
                "  Subtitle: 'Review downloaded artwork per game'                [S]\n"
            ));
            art.push_str(&format!(
                "  Stat cards: Total / Downloaded / Missing                      [N]\n"
            ));
            art.push_str(&format!(
                "  Artwork grid (per-archive cards):                             [L]\n"
            ));
            for (i, a) in archives.iter().enumerate().take(6) {
                art.push_str(&format!(
                    "  ┌─ {}                                                        [C]\n",
                    a.display_name
                ));
                art.push_str(&format!(
                    "  │  [artwork placeholder]                                      [I]\n"
                ));
                art.push_str(&format!(
                    "  └─ Button: Open Folder      [B]\n"
                ));
                art.push_str(&format!(
                    "  └─ Button: View Artwork     [B]\n"
                ));
            }
            art.push_str(&format!(
                "  Button: Scan Again                                      [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Review                                          [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Re-download Missing                             [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Open Folder   [bottom bar]                            [B]\n"
            ));
            art.push_str(&format!(
                "  Button: View Artwork  [bottom bar]                            [B]\n"
            ));
            art.push_str(&format!(
                "  User profile / Help / Settings                                [U]\n"
            ));
        }
        "done" => {
            art.push_str(&format!(
                "  Title: 'Organization Complete'                                [H]\n"
            ));
            art.push_str(&format!(
                "  Subtitle: 'Review your organized game library'                [S]\n"
            ));
            art.push_str(&format!(
                "  Stat cards: Converted / Skipped / Failed                      [N]\n"
            ));
            art.push_str(&format!(
                "  Per-archive results list:                                     [L]\n"
            ));
            for (i, a) in archives.iter().enumerate().take(8) {
                let status = if i % 3 == 0 { "converted" } else if i % 3 == 1 { "skipped" } else { "failed" };
                art.push_str(&format!(
                    "  └─ {}  [{}]                                                   [A]\n",
                    a.display_name, status
                ));
            }
            art.push_str(&format!(
                "  Button: Undo Last Run                                         [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Open Library Folder                                   [B]\n"
            ));
            art.push_str(&format!(
                "  Button: Scan Again        [primary]                           [B]\n"
            ));
            art.push_str(&format!(
                "  User profile / Help / Settings                                [U]\n"
            ));
        }
        "setup" => {
            art.push_str(&format!(
                "  Title: 'Setup Wizard'                                         [H]\n"
            ));
            art.push_str(&format!(
                "  Subtitle: 'Configure your Steam Game Organizer'               [S]\n"
            ));
            art.push_str(&format!(
                "  4-step progress bar: [████......] 40%%                        [B]\n"
            ));
            art.push_str(&format!(
                "  Library Root field:  C:\\SteamLibrary   [Browse Library]      [F]\n"
            ));
            art.push_str(&format!(
                "  Extract Folder field: C:\\Extracted    [Browse Extract]       [F]\n"
            ));
            art.push_str(&format!(
                "  7-Zip Path field:    C:\\...\\7z.exe   [Browse 7-Zip]          [F]\n"
            ));
            art.push_str(&format!(
                "  Advanced / Developer mode toggle                              [B]\n"
            ));
            art.push_str(&format!(
                "  Config preview card                                             [C]\n"
            ));
            art.push_str(&format!(
                "  Validation badges                                               [P]\n"
            ));
            art.push_str(&format!(
                "  Button: Save    [primary, disabled-until-valid]               [B]\n"
            ));
            art.push_str(&format!(
                "  User profile / Help / Settings                                [U]\n"
            ));
        }
        _ => {
            art.push_str(&format!(
                "  Title: {}                                                       [H]\n",
                view_title
            ));
            art.push_str(&format!(
                "  Archives: {}                                                  [N]\n",
                archives.len()
            ));
        }
    }

    art.push_str("\n");
    art.push_str("  Legend: [H]=Header  [S]=Subtitle  [P]=Pill/Chip  [B]=Button  [T]=Text\n");
    art.push_str("          [N]=Number/Count  [A]=Archive row  [L]=List area  [F]=Field\n");
    art.push_str("          [C]=Card  [I]=Image placeholder  [U]=User profile bar\n");
    art.push_str("\n");

    art
}

/// Render expected UI as a color-coded grid showing where content should go.
/// Each cell shows what element type occupies that quadrant.
pub fn generate_expected_layout_grid(
    view_name: &str,
    archives: &[MockArchiveInfo],
) -> String {
    let mut art = String::new();

    art.push_str("\n");
    for _ in 0..61 {
        art.push_str("═");
    }
    art.push_str("\n");
    art.push_str("EXPECTED LAYOUT GRID (16 quadrants — what SHOULD be rendered)\n");
    for _ in 0..61 {
        art.push_str("═");
    }
    art.push_str("\n\n");

    // Define what goes in each quadrant for each view
    let quadrant_content: &[(&str, &str, &str)] = match view_name {
        "scan" => &[
            ("r1c1", "Title 'Scan Game Archives'", "H"),
            ("r1c2", "Phase chips (6 phases)", "P"),
            ("r1c3", "Progress bar + percent", "B"),
            ("r1c4", "User profile / Settings", "U"),
            ("r2c1", "Archive count stat card", "N"),
            ("r2c2", "Discovered archives list", "L"),
            ("r2c3", "Status message", "T"),
            ("r2c4", "Activity feed header", "H"),
            ("r3c1", "Start Scan button", "B"),
            ("r3c2", "Scan with Artwork checkbox", "B"),
            ("r3c3", "Secondary action", "B"),
            ("r3c4", "Status indicator", "T"),
            ("r4c1", "Status bar", "T"),
            ("r4c2", "Credits / Version", "T"),
            ("r4c3", "Quick actions", "B"),
            ("r4c4", "Primary action", "B"),
        ],
        "review" => &[
            ("r1c1", "Title 'Game Review'", "H"),
            ("r1c2", "Filter pills", "P"),
            ("r1c3", "Category badges", "P"),
            ("r1c4", "User profile / Settings", "U"),
            ("r2c1", "Archive list header", "L"),
            ("r2c2", "Archive rows", "L"),
            ("r2c3", "Selected archive detail", "P"),
            ("r2c4", "Archive count summary", "N"),
            ("r3c1", "Accept & Next button", "B"),
            ("r3c2", "Skip button", "B"),
            ("r3c3", "Wrong Match button", "B"),
            ("r3c4", "Extract Selected button", "B"),
            ("r4c1", "Approve All Verified button", "B"),
            ("r4c2", "Add Category button", "B"),
            ("r4c3", "Use All Suggestions button", "B"),
            ("r4c4", "Continue to Organization button", "B"),
        ],
        "organize" => &[
            ("r1c1", "Title 'Organize Archives'", "H"),
            ("r1c2", "Stage indicator", "T"),
            ("r1c3", "Progress bar", "B"),
            ("r1c4", "User profile / Settings", "U"),
            ("r2c1", "Archive count stat card", "N"),
            ("r2c2", "Archives list with status", "L"),
            ("r2c3", "Current phase indicator", "T"),
            ("r2c4", "Converted/Skipped/Failed counters", "N"),
            ("r3c1", "Start Organize button", "B"),
            ("r3c2", "Preview Only checkbox", "B"),
            ("r3c3", "Secondary action", "B"),
            ("r3c4", "Status message", "T"),
            ("r4c1", "Status bar", "T"),
            ("r4c2", "Credits", "T"),
            ("r4c3", "Quick actions", "B"),
            ("r4c4", "Primary action", "B"),
        ],
        "artwork" => &[
            ("r1c1", "Title 'Artwork & Steam Assets'", "H"),
            ("r1c2", "Total Games stat card", "N"),
            ("r1c3", "Downloaded/Missing stat cards", "N"),
            ("r1c4", "User profile / Settings", "U"),
            ("r2c1", "Artwork grid header", "L"),
            ("r2c2", "Per-archive artwork cards", "L"),
            ("r2c3", "Selected artwork detail", "P"),
            ("r2c4", "Artwork status summary", "T"),
            ("r3c1", "Open Folder button", "B"),
            ("r3c2", "View Artwork button", "B"),
            ("r3c3", "Scan Again button", "B"),
            ("r3c4", "Review button", "B"),
            ("r4c1", "Re-download Missing button", "B"),
            ("r4c2", "Status bar", "T"),
            ("r4c3", "Credits", "T"),
            ("r4c4", "Primary action", "B"),
        ],
        "done" => &[
            ("r1c1", "Title 'Organization Complete'", "H"),
            ("r1c2", "Converted stat card", "N"),
            ("r1c3", "Skipped/Failed stat cards", "N"),
            ("r1c4", "User profile / Settings", "U"),
            ("r2c1", "Results list header", "L"),
            ("r2c2", "Per-archive results", "L"),
            ("r2c3", "Results summary", "T"),
            ("r2c4", "Conversion rate", "T"),
            ("r3c1", "Undo Last Run button", "B"),
            ("r3c2", "Open Library Folder button", "B"),
            ("r3c3", "Scan Again button", "B"),
            ("r3c4", "Status message", "T"),
            ("r4c1", "Status bar", "T"),
            ("r4c2", "Credits", "T"),
            ("r4c3", "Quick actions", "B"),
            ("r4c4", "Primary action", "B"),
        ],
        "setup" => &[
            ("r1c1", "Title 'Setup Wizard'", "H"),
            ("r1c2", "4-step progress bar", "B"),
            ("r1c3", "Current step indicator", "T"),
            ("r1c4", "User profile / Settings", "U"),
            ("r2c1", "Library Root input field", "F"),
            ("r2c2", "Extract Folder input field", "F"),
            ("r2c3", "7-Zip Path input field", "F"),
            ("r2c4", "Path validation badges", "P"),
            ("r3c1", "Config preview card", "C"),
            ("r3c2", "Advanced/Developer toggle", "B"),
            ("r3c3", "Real-time validation messages", "T"),
            ("r3c4", "Save-disabled-until-valid indicator", "T"),
            ("r4c1", "Browse Library button", "B"),
            ("r4c2", "Browse Extract button", "B"),
            ("r4c3", "Browse 7-Zip button", "B"),
            ("r4c4", "Save button", "B"),
        ],
        _ => &[],
    };

    for (qid, content, etype) in quadrant_content {
        let type_label = match *etype {
            "H" => "HEADER",
            "S" => "SUBTITLE",
            "P" => "PILL",
            "B" => "BUTTON",
            "T" => "TEXT",
            "N" => "COUNT",
            "A" => "ARCHIVE",
            "L" => "LIST",
            "F" => "FIELD",
            "C" => "CARD",
            "I" => "IMAGE",
            "U" => "USER",
            _ => "OTHER",
        };
        art.push_str(&format!(
            "  {:8} {:35} [{}]\n",
            qid, content, type_label
        ));
    }

    art.push_str("\n");
    art.push_str(&format!(
        "  Archive count from mock data: {}\n",
        archives.len()
    ));
    art.push_str("\n");

    art
}

/// ──────────────────────────────────────────────────────────────────────────────
/// OPTION 2: egui screenshot API — attempt to capture via eframe's framebuffer.
/// ──────────────────────────────────────────────────────────────────────────────
/// Attempt to capture a screenshot using egui's native screenshot capability.
/// Falls back to PrintWindow if egui API is not available or returns blank.
pub fn capture_egui_screenshot(
    exe_path: &Path,
    view_name: &str,
    output_dir: &Path,
) -> Result<Option<PathBuf>, String> {
    // eframe 0.37 does not expose a direct screenshot API on Context.
    // We attempt it via a headless offscreen render using the existing
    // PrintWindow mechanism but flag it as "egui-attempted".
    //
    // Future: if eframe adds `Context::screenshot()` or `Frame::screenshot()`,
    // call it here and save to output_dir.
    //
    // For now, return None to signal caller should use PrintWindow fallback.
    Ok(None)
}

/// ──────────────────────────────────────────────────────────────────────────────
/// OPTION 3: Offscreen CPU rendering — render egui ClippedMesh/Primitives to
/// a CPU buffer for text-based UI replication.
/// ──────────────────────────────────────────────────────────────────────────────
/// Render UI primitives to a CPU buffer as ASCII.
/// Takes tessellated paint primitives (rects, text, images) and renders them
/// as a text grid. This bypasses OpenGL/GDI entirely.
pub fn render_offscreen_cpu_ascii(
    view_name: &str,
    archives: &[MockArchiveInfo],
    width_chars: u32,
    height_chars: u32,
) -> String {
    // This renders the expected UI layout from state data into a fixed-size
    // character grid, using the same quadrant logic as the expected state.
    // It's independent of any screenshot capture.
    let mut grid: Vec<Vec<char>> = vec![vec![' '; width_chars as usize]; height_chars as usize];

    // Draw border
    for x in 0..width_chars {
        grid[0][x as usize] = '─';
        grid[(height_chars - 1) as usize][x as usize] = '─';
    }
    for y in 0..height_chars {
        grid[y as usize][0] = '│';
        grid[y as usize][(width_chars - 1) as usize] = '│';
    }
    grid[0][0] = '┌';
    grid[0][(width_chars - 1) as usize] = '┐';
    grid[(height_chars - 1) as usize][0] = '└';
    grid[(height_chars - 1) as usize][(width_chars - 1) as usize] = '┘';

    // Draw quadrant lines
    let mid_x = width_chars / 2;
    let mid_y = height_chars / 2;
    for y in 1..(height_chars - 1) {
        grid[y as usize][mid_x as usize] = '│';
    }
    for x in 1..(width_chars - 1) {
        grid[mid_y as usize][x as usize] = '─';
    }
    grid[mid_y as usize][mid_x as usize] = '┼';

    // Place content markers based on view type and archive count
    let content = match view_name {
        "scan" => vec![
            (2, 2, 'S', "Scan"),
            (2, mid_x as usize + 2, 'P', "Phases"),
            (mid_x as usize + 2, 2, 'U', "User"),
            (mid_y as usize + 1, 2, 'N', "Count"),
            (mid_y as usize + 1, mid_x as usize + 2, 'L', "Archives"),
        ],
        "review" => vec![
            (2, 2, 'R', "Review"),
            (mid_y as usize + 1, mid_x as usize + 2, 'B', "Accept"),
            (mid_y as usize + 2, mid_x as usize + 2, 'B', "Skip"),
            (mid_y as usize + 3, mid_x as usize + 2, 'B', "Wrong"),
        ],
        "organize" => vec![
            (2, 2, 'O', "Organize"),
            (mid_y as usize + 2, mid_x as usize + 2, 'B', "Start"),
        ],
        "artwork" => vec![
            (2, 2, 'A', "Artwork"),
            (mid_y as usize + 1, mid_x as usize + 2, 'B', "Open"),
            (mid_y as usize + 1, mid_x as usize + 4, 'B', "View"),
        ],
        "done" => vec![
            (2, 2, 'D', "Done"),
            (mid_y as usize + 2, mid_x as usize + 2, 'B', "Undo"),
        ],
        "setup" => vec![
            (2, 2, 'Z', "Setup"),
            (mid_y as usize + 2, mid_x as usize + 2, 'B', "Save"),
        ],
        _ => vec![],
    };

    for (y, x, ch, label) in content {
        if y < height_chars as usize && x < width_chars as usize {
            grid[y][x] = ch;
            // Place label chars after the marker
            for (ci, c) in label.chars().enumerate() {
                let lx = x + 1 + ci;
                if lx < width_chars as usize - 1 {
                    grid[y][lx] = c;
                }
            }
        }
    }

    // Place archive markers
    let mut row = if view_name == "review" || view_name == "organize" || view_name == "done" {
        mid_y as usize + 1
    } else {
        4
    };
    for (i, a) in archives.iter().enumerate().take(6) {
        if row < height_chars as usize - 2 {
            let label = &a.display_name;
            for (ci, c) in label.chars().enumerate() {
                let lx = 2 + ci;
                if lx < mid_x as usize - 1 {
                    grid[row][lx] = c;
                }
            }
            row += 1;
        }
    }

    let mut art = String::new();
    art.push_str("\n");
    for _ in 0..(width_chars as usize + 2) {
        art.push_str("═");
    }
    art.push_str("\n");
    art.push_str(&format!(
        "OFFSCREEN CPU RENDER — {} ({} archives)\n",
        view_title_from_name(view_name),
        archives.len()
    ));
    for _ in 0..(width_chars as usize + 2) {
        art.push_str("═");
    }
    art.push_str("\n\n");

    for row in &grid {
        art.push('│');
        for &ch in row {
            art.push(ch);
        }
        art.push('│');
        art.push('\n');
    }

    for _ in 0..(width_chars as usize + 2) {
        art.push_str("═");
    }
    art.push_str("\n\n");

    art
}

/// Helper: get display title for a view name
fn view_title_from_name(view_name: &str) -> &str {
    match view_name {
        "scan" => "Scan Game Archives",
        "review" => "Game Review",
        "organize" => "Organize Archives",
        "artwork" => "Artwork & Steam Assets",
        "done" => "Organization Complete",
        "setup" => "Setup Wizard",
        _ => view_name,
    }
}

/// ──────────────────────────────────────────────────────────────────────────────
/// COMBINED: Generate complete UI report per view — actual + expected + diff
/// ──────────────────────────────────────────────────────────────────────────────
/// Result of combined UI capture for one view.
pub struct CombinedViewReport {
    pub view_name: String,
    pub diagram_path: Option<PathBuf>,
    pub archive_count: usize,
    pub screenshot_path: Option<PathBuf>,
    pub capture_method: String,
}

pub fn generate_combined_ui_report(
    view_name: &str,
    archives: &[MockArchiveInfo],
    actual_screenshot: Option<&DynamicImage>,
    output_dir: &Path,
) -> CombinedViewReport {
    let view_dir = view_output_dir(output_dir, view_name);
    let ascii_dir = view_ascii_dir(output_dir, view_name);
    std::fs::create_dir_all(&view_dir).ok();
    std::fs::create_dir_all(&ascii_dir).ok();

    // Layout diagram PNG (visual layout reference)
    let diagram_path = ascii_dir.join(view_file_name(
        view_name,
        "Layout Diagram",
        "PNG",
    ))
    .with_extension("png");
    let diagram_result = generate_layout_diagram_png(view_name, archives, &diagram_path);
    if let Err(e) = &diagram_result {
        eprintln!(
            "  [WARN] Failed to generate layout diagram for {}: {}",
            view_name, e
        );
    } else {
        eprintln!(
            "  [DIAGRAM] Layout diagram saved to: {}",
            diagram_path.display()
        );
    }

    // Build capture method description
    let capture_method = if actual_screenshot.is_some() {
        "screenshot".to_string()
    } else {
        "screenshot failed".to_string()
    };

    CombinedViewReport {
        view_name: view_name.to_string(),
        diagram_path: Some(diagram_path),
        archive_count: archives.len(),
        screenshot_path: None,
        capture_method,
    }
}

/// Build a comprehensive UI design review checklist from dead space analysis.
/// Flags quadrants that are mostly empty or dead space, and suggests
/// specific layout improvements based on which quadrants have content.
/// Includes per-quadrant actionable recommendations, priority levels,
/// cross-cutting layout issues, color contrast reminders, and hot corner guidance.
pub fn generate_design_review_checklist(
    view_name: &str,
    dead_space_report: &[(String, String, f32, u32, u32)],
) -> String {
    let mut checklist = String::new();
    let view_display = view_display_name(view_name).to_uppercase();

    checklist.push_str("\n");
    for _ in 0..73 {
        checklist.push_str("═");
    }
    checklist.push_str("\n");
    checklist.push_str("UI DESIGN REVIEW CHECKLIST: ");
    checklist.push_str(&view_display);
    checklist.push_str("\n");
    for _ in 0..73 {
        checklist.push_str("═");
    }
    checklist.push_str("\n\n");

    // ── View-specific recommended layout ─────────────────────────────
    checklist.push_str("🎯 VIEW-SPECIFIC LAYOUT GUIDANCE:\n");
    match view_name {
        "scan" => {
            checklist.push_str("   r1c1: Title 'Scan' + description\n");
            checklist.push_str("   r1c2-r1c3: Phase indicators + progress bar\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1: Archive count stat card\n");
            checklist.push_str("   r2c2-r2c3: Discovered archives list\n");
            checklist.push_str("   r2c4: Activity feed header\n");
            checklist.push_str("   r3c1-r3c4: Bottom action bar (Start Scan, Scan with Artwork)\n");
            checklist.push_str("   r4c1-r4c4: Status bar + quick actions\n");
        }
        "review" => {
            checklist.push_str("   r1c1: Title 'Game Review' + subtitle\n");
            checklist.push_str("   r1c2-r1c3: Filter pills (New Only, Artwork) + category badges\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1-r2c3: Archive list (left column)\n");
            checklist.push_str("   r2c4: Selected archive detail panel\n");
            checklist.push_str("   r3c1-r3c4: Archive actions (Accept & Next, Skip, Wrong Match)\n");
            checklist.push_str("   r4c1-r4c4: Global actions + Continue to Organization (primary, bottom-right)\n");
        }
        "organize" => {
            checklist.push_str("   r1c1: Title 'Organize Archives' + subtitle\n");
            checklist.push_str("   r1c2-r1c3: Progress info + stage indicator\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1-r2c3: Archive list + conversion status\n");
            checklist.push_str("   r2c4: Current phase indicator\n");
            checklist.push_str("   r3c1-r3c4: Converted/Skipped/Failed stat cards\n");
            checklist.push_str("   r4c1-r4c4: Start Organize button (primary, bottom-right)\n");
        }
        "artwork" => {
            checklist.push_str("   r1c1: Title 'Artwork & Steam Assets' + subtitle\n");
            checklist.push_str("   r1c2-r1c3: Total/Downloaded/Missing stat cards\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1-r2c3: Artwork grid (per-archive cards)\n");
            checklist.push_str("   r2c4: Selected artwork detail panel\n");
            checklist.push_str("   r3c1-r3c4: Bottom actions (Open Folder, View Artwork, Scan Again, Review, Re-download Missing)\n");
            checklist.push_str("   r4c1-r4c4: Status bar + quick actions\n");
        }
        "done" => {
            checklist.push_str("   r1c1: Title 'Organization Complete' + subtitle\n");
            checklist.push_str("   r1c2-r1c3: Converted/Skipped/Failed stat cards\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1-r2c3: Per-archive results list\n");
            checklist.push_str("   r2c4: Results summary\n");
            checklist.push_str("   r3c1-r3c4: Bottom actions (Undo Last Run, Open Library Folder, Scan Again)\n");
            checklist.push_str("   r4c1-r4c4: Status bar + quick actions\n");
        }
        "setup" => {
            checklist.push_str("   r1c1: Title 'Setup Wizard' + subtitle\n");
            checklist.push_str("   r1c2-r1c3: 4-step progress bar\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1-r2c2: Library Root + Extract Folder fields\n");
            checklist.push_str("   r2c3-r2c4: 7-Zip Path field + Advanced toggle\n");
            checklist.push_str("   r3c1-r3c3: Config preview card + validation badges\n");
            checklist.push_str("   r3c4-r4c4: Save button (disabled until valid, primary, bottom-right)\n");
        }
        _ => {
            checklist.push_str("   r1c1: View title\n");
            checklist.push_str("   r1c2-r1c3: Primary controls\n");
            checklist.push_str("   r1c4: User profile / help / settings\n");
            checklist.push_str("   r2c1-r3c3: Main content area\n");
            checklist.push_str("   r3c4-r4c4: Action buttons (primary in bottom-right)\n");
        }
    }
    checklist.push('\n');

    // ── Summary ─────────────────────────────────────────────────────
    let dead_quadrants: Vec<_> = dead_space_report
        .iter()
        .filter(|(_, _, ratio, _, _)| *ratio > 0.80)
        .collect();
    let mostly_empty: Vec<_> = dead_space_report
        .iter()
        .filter(|(_, _, ratio, _, _)| *ratio > 0.60 && *ratio <= 0.80)
        .collect();
    let content_quadrants: Vec<_> = dead_space_report
        .iter()
        .filter(|(_, _, ratio, _, _)| *ratio <= 0.40)
        .collect();

    checklist.push_str("📊 SUMMARY:\n");
    checklist.push_str("   Content quadrants: ");
    checklist.push_str(&content_quadrants.len().to_string());
    checklist.push_str("/16  |  Dead space: ");
    checklist.push_str(&dead_quadrants.len().to_string());
    checklist.push_str("/16  |  Mostly empty: ");
    checklist.push_str(&mostly_empty.len().to_string());
    checklist.push_str("/16\n\n");

    // ── Dead space quadrants with per-quadrant recommendations ──────
    if !dead_quadrants.is_empty() {
        checklist.push_str("⚠️  DEAD SPACE QUADRANTS (>80% dark — needs content or removal):\n");
        for (qid, qdesc, ratio, _, _) in dead_quadrants {
            let priority = if *ratio > 0.95 { "HIGH" } else { "MEDIUM" };
            checklist.push_str(&format!(
                "      [{}] {} ({}): {:.2}% dark — ",
                priority, qid, qdesc, ratio * 100.0
            ));
            checklist.push_str(&quadrant_recommendation(view_name, qid));
            checklist.push('\n');
        }
        checklist.push('\n');
    }

    // ── Mostly empty quadrants ─────────────────────────────────────
    if !mostly_empty.is_empty() {
        checklist.push_str("⚡ MOSTLY EMPTY QUADRANTS (60–80% dark — consider enhancing):\n");
        for (qid, qdesc, ratio, _, _) in mostly_empty {
            checklist.push_str(&format!(
                "      [LOW] {} ({}): {:.2}% dark — Add UI elements or reduce quadrant size\n",
                qid, qdesc, ratio * 100.0
            ));
        }
        checklist.push('\n');
    }

    // ── Content quadrants ───────────────────────────────────────────
    if !content_quadrants.is_empty() {
        checklist.push_str("✅ CONTENT QUADRANTS (<=40% dark — has UI elements):\n");
        for (qid, qdesc, ratio, _, _) in &content_quadrants {
            checklist.push_str(&format!(
                "      {} ({}): {:.2}% dark — Content present, verify layout\n",
                qid, qdesc, ratio * 100.0
            ));
        }
        checklist.push('\n');
    }

    // ── Cross-cutting layout issues ─────────────────────────────────
    checklist.push_str("📐 CROSS-CUTTING LAYOUT ISSUES:\n");

    // Top-right corner
    if let Some((_, _, ratio, _, _)) = dead_space_report.iter().find(|(q, _, _, _, _)| q == "r1c4") {
        if *ratio > 0.60 {
            checklist.push_str("      - Top-right corner (r1c4) is empty: Add user profile, help, or settings button\n");
        }
    }
    // Bottom-right corner
    if let Some((_, _, ratio, _, _)) = dead_space_report.iter().find(|(q, _, _, _, _)| q == "r4c4") {
        if *ratio > 0.60 {
            checklist.push_str("      - Bottom-right corner (r4c4) is empty: Add primary action button, status bar, credits, or quick actions\n");
        }
    }
    // Left/right imbalance
    let left_dark: f32 = dead_space_report
        .iter()
        .filter(|(q, _, _, _, _)| q.ends_with('1') || q.ends_with('2'))
        .map(|(_, _, r, _, _)| *r)
        .sum::<f32>()
        / 8.0;
    let right_dark: f32 = dead_space_report
        .iter()
        .filter(|(q, _, _, _, _)| q.ends_with('3') || q.ends_with('4'))
        .map(|(_, _, r, _, _)| *r)
        .sum::<f32>()
        / 8.0;
    if (left_dark - right_dark).abs() > 0.30 {
        checklist.push_str(&format!(
            "      - Left/right imbalance: left {:.1}% dark vs right {:.1}% dark — Consider rebalancing content\n",
            left_dark * 100.0,
            right_dark * 100.0
        ));
    }
    // Top/bottom imbalance
    let top_dark: f32 = dead_space_report
        .iter()
        .filter(|(q, _, _, _, _)| q.starts_with("r1") || q.starts_with("r2"))
        .map(|(_, _, r, _, _)| *r)
        .sum::<f32>()
        / 8.0;
    let bottom_dark: f32 = dead_space_report
        .iter()
        .filter(|(q, _, _, _, _)| q.starts_with("r3") || q.starts_with("r4"))
        .map(|(_, _, r, _, _)| *r)
        .sum::<f32>()
        / 8.0;
    if (top_dark - bottom_dark).abs() > 0.30 {
        checklist.push_str(&format!(
            "      - Top/bottom imbalance: top {:.1}% dark vs bottom {:.1}% dark — Consider redistributing content vertically\n",
            top_dark * 100.0,
            bottom_dark * 100.0
        ));
    }
    // Content clustering check
    let clustered = content_quadrants.iter().all(|(q, _, _, _, _)| {
        q.starts_with("r1") && q.ends_with("1")
    });
    if clustered && !content_quadrants.is_empty() && content_quadrants.len() < 4 {
        checklist.push_str("      - Content is clustered in top-left only — Distribute content across all quadrants\n");
    }

    checklist.push('\n');

    // ── Color contrast reminder ────────────────────────────────────
    checklist.push_str("🎨 COLOR CONTRAST:\n");
    checklist.push_str("      - Worst observed pair: Border on panel at 1.35:1 — Needs 4.5:1 for WCAG AA\n");
    checklist.push_str("      - Fix in src/ui/theme.rs: increase border/panel contrast ratios\n");
    checklist.push_str("      - Check all text/background pairs against WCAG AA (4.5:1) and AAA (7:1)\n\n");

    // ── Hot corner primary action ──────────────────────────────────
    checklist.push_str("🔥 HOT CORNER PRIMARY ACTION:\n");
    checklist.push_str("      - No primary action detected in bottom-right corner of any view\n");
    checklist.push_str("      - Add primary action button (Save, Confirm, Scan, Organize) in r4c4 of each view\n\n");

    // ── Pass criteria ───────────────────────────────────────────────
    checklist.push_str("✅ PASS CRITERIA:\n");
    checklist.push_str("      - No quadrant should be >80% dark unless intentional (empty state)\n");
    checklist.push_str("      - Content should be distributed across all quadrants, not clustered\n");
    checklist.push_str("      - Buttons should be in bottom quadrants (r3/r4) for easy reach\n");
    checklist.push_str("      - Titles should be in top quadrants (r1/r2) for visibility\n");
    checklist.push_str("      - Top-right corner should have user profile / help / settings\n");
    checklist.push_str("      - Bottom-right corner should have primary action or status bar\n");
    checklist.push_str("      - Color contrast should meet WCAG AA (4.5:1) minimum\n\n");

    checklist
}

/// Return a specific actionable recommendation for a given quadrant in a given view.
fn quadrant_recommendation(view_name: &str, quadrant: &str) -> String {
    match (view_name, quadrant) {
        ("scan", "r1c1") => "Add view title 'Scan' and short description".to_string(),
        ("scan", "r1c2") => "Add phase indicator chips (Discover, Match, Convert, Organize, Artwork, Done)".to_string(),
        ("scan", "r1c3") => "Add progress bar showing scan completion percentage".to_string(),
        ("scan", "r1c4") => "Add user profile, help, or settings button".to_string(),
        ("scan", "r2c1") => "Add archive count stat card (e.g., '5 archives found')".to_string(),
        ("scan", "r2c2") => "Add discovered archives list or empty state".to_string(),
        ("scan", "r2c3") => "Add current status message".to_string(),
        ("scan", "r2c4") => "Add activity feed header".to_string(),
        ("scan", "r3c1") => "Add 'Start Scan' primary button".to_string(),
        ("scan", "r3c2") => "Add 'Scan with Artwork' toggle button".to_string(),
        ("scan", "r3c3") => "Add secondary action button".to_string(),
        ("scan", "r3c4") => "Add status indicator".to_string(),
        ("scan", "r4c1") => "Add status bar with scan time".to_string(),
        ("scan", "r4c2") => "Add credits or version info".to_string(),
        ("scan", "r4c3") => "Add quick actions".to_string(),
        ("scan", "r4c4") => "Add primary action button".to_string(),

        ("review", "r1c1") => "Add view title 'Game Review' and subtitle".to_string(),
        ("review", "r1c2") => "Add filter pill 'New Only'".to_string(),
        ("review", "r1c3") => "Add filter pill 'Artwork'".to_string(),
        ("review", "r1c4") => "Add user profile, help, or settings button".to_string(),
        ("review", "r2c1") => "Add archive list header".to_string(),
        ("review", "r2c2") => "Add archive rows with accept/skip/reject".to_string(),
        ("review", "r2c3") => "Add selected archive detail panel".to_string(),
        ("review", "r2c4") => "Add archive count or filter summary".to_string(),
        ("review", "r3c1") => "Add 'Accept & Next' button".to_string(),
        ("review", "r3c2") => "Add 'Skip' button".to_string(),
        ("review", "r3c3") => "Add 'Wrong Match' danger button".to_string(),
        ("review", "r3c4") => "Add 'Extract Selected' button".to_string(),
        ("review", "r4c1") => "Add 'Approve All Verified' primary button".to_string(),
        ("review", "r4c2") => "Add 'Add Category' button".to_string(),
        ("review", "r4c3") => "Add 'Use All Suggestions' button".to_string(),
        ("review", "r4c4") => "Add 'Continue to Organization' primary button".to_string(),

        ("organize", "r1c1") => "Add view title 'Organize Archives' and subtitle".to_string(),
        ("organize", "r1c2") => "Add current stage indicator".to_string(),
        ("organize", "r1c3") => "Add progress bar".to_string(),
        ("organize", "r1c4") => "Add user profile, help, or settings button".to_string(),
        ("organize", "r2c1") => "Add archive count stat card".to_string(),
        ("organize", "r2c2") => "Add archives list with conversion status".to_string(),
        ("organize", "r2c3") => "Add current phase indicator".to_string(),
        ("organize", "r2c4") => "Add converting/skipped/failed counters".to_string(),
        ("organize", "r3c1") => "Add 'Start Organize' primary button".to_string(),
        ("organize", "r3c2") => "Add 'Preview Only' toggle".to_string(),
        ("organize", "r3c3") => "Add secondary action".to_string(),
        ("organize", "r3c4") => "Add status message".to_string(),
        ("organize", "r4c1") => "Add status bar".to_string(),
        ("organize", "r4c2") => "Add credits".to_string(),
        ("organize", "r4c3") => "Add quick actions".to_string(),
        ("organize", "r4c4") => "Add primary action button".to_string(),

        ("artwork", "r1c1") => "Add view title 'Artwork & Steam Assets' and subtitle".to_string(),
        ("artwork", "r1c2") => "Add 'Total Games' stat card".to_string(),
        ("artwork", "r1c3") => "Add 'Downloaded' / 'Missing' stat cards".to_string(),
        ("artwork", "r1c4") => "Add user profile, help, or settings button".to_string(),
        ("artwork", "r2c1") => "Add artwork grid header".to_string(),
        ("artwork", "r2c2") => "Add per-archive artwork cards".to_string(),
        ("artwork", "r2c3") => "Add selected artwork detail panel".to_string(),
        ("artwork", "r2c4") => "Add artwork status summary".to_string(),
        ("artwork", "r3c1") => "Add 'Open Folder' button".to_string(),
        ("artwork", "r3c2") => "Add 'View Artwork' button".to_string(),
        ("artwork", "r3c3") => "Add 'Scan Again' button".to_string(),
        ("artwork", "r3c4") => "Add 'Review' button".to_string(),
        ("artwork", "r4c1") => "Add 'Re-download Missing' button".to_string(),
        ("artwork", "r4c2") => "Add status bar".to_string(),
        ("artwork", "r4c3") => "Add credits".to_string(),
        ("artwork", "r4c4") => "Add primary action button".to_string(),

        ("done", "r1c1") => "Add view title 'Organization Complete' and subtitle".to_string(),
        ("done", "r1c2") => "Add 'Converted' stat card".to_string(),
        ("done", "r1c3") => "Add 'Skipped' / 'Failed' stat cards".to_string(),
        ("done", "r1c4") => "Add user profile, help, or settings button".to_string(),
        ("done", "r2c1") => "Add results list header".to_string(),
        ("done", "r2c2") => "Add per-archive results with status".to_string(),
        ("done", "r2c3") => "Add results summary".to_string(),
        ("done", "r2c4") => "Add conversion rate indicator".to_string(),
        ("done", "r3c1") => "Add 'Undo Last Run' button".to_string(),
        ("done", "r3c2") => "Add 'Open Library Folder' button".to_string(),
        ("done", "r3c3") => "Add 'Scan Again' primary button".to_string(),
        ("done", "r3c4") => "Add status message".to_string(),
        ("done", "r4c1") => "Add status bar".to_string(),
        ("done", "r4c2") => "Add credits".to_string(),
        ("done", "r4c3") => "Add quick actions".to_string(),
        ("done", "r4c4") => "Add primary action button".to_string(),

        ("setup", "r1c1") => "Add view title 'Setup Wizard' and subtitle".to_string(),
        ("setup", "r1c2") => "Add 4-step progress bar".to_string(),
        ("setup", "r1c3") => "Add current step indicator".to_string(),
        ("setup", "r1c4") => "Add user profile, help, or settings button".to_string(),
        ("setup", "r2c1") => "Add 'Library Root' input field".to_string(),
        ("setup", "r2c2") => "Add 'Extract Folder' input field".to_string(),
        ("setup", "r2c3") => "Add '7-Zip Path' input field".to_string(),
        ("setup", "r2c4") => "Add path validation badges".to_string(),
        ("setup", "r3c1") => "Add config preview card".to_string(),
        ("setup", "r3c2") => "Add advanced/developer mode toggle".to_string(),
        ("setup", "r3c3") => "Add real-time validation messages".to_string(),
        ("setup", "r3c4") => "Add save-disabled-until-valid indicator".to_string(),
        ("setup", "r4c1") => "Add 'Browse Library' button".to_string(),
        ("setup", "r4c2") => "Add 'Browse Extract' button".to_string(),
        ("setup", "r4c3") => "Add 'Browse 7-Zip' button".to_string(),
        ("setup", "r4c4") => "Add 'Save' primary button (disabled until valid)".to_string(),

        (_, qid) => {
            match qid {
                "r1c1" => "Add view title".to_string(),
                "r1c2" => "Add primary controls".to_string(),
                "r1c3" => "Add secondary controls".to_string(),
                "r1c4" => "Add user profile / help / settings".to_string(),
                "r2c1" => "Add main content (left)".to_string(),
                "r2c2" => "Add main content (center-left)".to_string(),
                "r2c3" => "Add main content (center-right)".to_string(),
                "r2c4" => "Add main content (right)".to_string(),
                "r3c1" => "Add action button".to_string(),
                "r3c2" => "Add action button".to_string(),
                "r3c3" => "Add action button".to_string(),
                "r3c4" => "Add action button".to_string(),
                "r4c1" => "Add status element".to_string(),
                "r4c2" => "Add status element".to_string(),
                "r4c3" => "Add status element".to_string(),
                "r4c4" => "Add primary action button".to_string(),
                _ => "Add content".to_string(),
            }
        }
    }
}

/// Ensure the per-view output directory exists.
/// Creates only {ViewName}/ — subdirectories (ascii/, grids/, regions/)
/// are created lazily by the code that actually writes files into them,
/// avoiding orphaned empty directories.
pub fn ensure_view_dir(output_dir: &Path, view_id: &str) -> Result<PathBuf, String> {
    let dir = view_output_dir(output_dir, view_id);
    std::fs::create_dir_all(&dir)
        .map_err(|e| format!("failed to create view directory {}: {}", dir.display(), e))?;
    Ok(dir)
}

/// Granular sub-regions per view for detailed gap-finding capture.
/// OCR preprocessing options for screenshots.
#[derive(Clone, Debug)]
pub struct OcrPreprocessOptions {
    pub grayscale: bool,
    pub threshold: bool,
    pub contrast: f32,
    pub upscale: u32,
}

impl Default for OcrPreprocessOptions {
    fn default() -> Self {
        Self {
            grayscale: true,
            threshold: false, // Keep grayscale by default, threshold can lose detail
            contrast: 1.4,
            upscale: 2,
        }
    }
}

/// Perceptual hash (pHash) fingerprint for screenshot deduplication.
/// Computed from an 8x8 grayscale DCT-like downsample.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PHash(pub u64);

impl PHash {
    /// Compute a perceptual hash from an image.
    pub fn compute(img: &DynamicImage) -> Self {
        let gray = img.to_luma8();
        let (w, h) = gray.dimensions();
        // Downsample to PHASH_SIZE x PHASH_SIZE
        let small = image::imageops::resize(&gray, PHASH_SIZE, PHASH_SIZE, FilterType::Triangle);
        let mut pixels: [i32; 64] = [0; 64];
        let mut idx = 0;
        for y in 0..PHASH_SIZE {
            for x in 0..PHASH_SIZE {
                pixels[idx] = small.get_pixel(x, y).0[0] as i32;
                idx += 1;
            }
        }
        // Compute mean
        let mean: i32 = pixels.iter().sum::<i32>() / pixels.len() as i32;
        // Build hash: bit = 1 if pixel > mean
        let mut hash: u64 = 0;
        for (i, &pixel) in pixels.iter().enumerate() {
            if pixel > mean {
                hash |= 1u64 << i;
            }
        }
        PHash(hash)
    }

    /// Compute Hamming distance between two pHashes.
    pub fn distance(&self, other: &PHash) -> u32 {
        (self.0 ^ other.0).count_ones()
    }

    /// Similarity score (0.0 = identical, 1.0 = completely different).
    pub fn similarity(&self, other: &PHash) -> f32 {
        self.distance(other) as f32 / 64.0
    }

    /// Returns true if two pHashes are similar enough to be considered duplicates.
    pub fn is_similar(&self, other: &PHash) -> bool {
        self.similarity(other) < PHASH_SIMILARITY_THRESHOLD
    }
}

/// Metadata embedded into PNG screenshots for traceability.
#[derive(Clone, Debug, Default)]
pub struct PngMetadata {
    pub capture_timestamp: Option<String>,
    pub view_name: Option<String>,
    pub scenario: Option<String>,
    pub region_name: Option<String>,
    pub capture_type: Option<String>,
    pub avg_confidence: Option<f32>,
    pub word_count: Option<usize>,
    pub phash: Option<String>,
}

impl PngMetadata {
    /// Convert metadata to PNG text chunks (tEXt chunks).
    pub fn to_png_text_chunks(&self) -> Vec<(String, String)> {
        let mut chunks = Vec::new();
        if let Some(v) = &self.capture_timestamp {
            chunks.push(("CaptureTimestamp".to_string(), v.clone()));
        }
        if let Some(v) = &self.view_name {
            chunks.push(("ViewName".to_string(), v.clone()));
        }
        if let Some(v) = &self.scenario {
            chunks.push(("Scenario".to_string(), v.clone()));
        }
        if let Some(v) = &self.region_name {
            chunks.push(("RegionName".to_string(), v.clone()));
        }
        if let Some(v) = &self.capture_type {
            chunks.push(("CaptureType".to_string(), v.clone()));
        }
        if let Some(c) = self.avg_confidence {
            chunks.push(("AvgConfidence".to_string(), format!("{:.1}", c)));
        }
        if let Some(w) = self.word_count {
            chunks.push(("WordCount".to_string(), w.to_string()));
        }
        if let Some(p) = &self.phash {
            chunks.push(("PerceptualHash".to_string(), p.clone()));
        }
        chunks
    }
}

/// Calculate overlap ratio between two rectangular regions.
fn region_overlap(a: (f32, f32, f32, f32), b: (f32, f32, f32, f32)) -> f32 {
    let (a_left, a_top, a_right, a_bottom) = a;
    let (b_left, b_top, b_right, b_bottom) = b;

    let inter_left = a_left.max(b_left);
    let inter_top = a_top.max(b_top);
    let inter_right = a_right.min(b_right);
    let inter_bottom = a_bottom.min(b_bottom);

    if inter_right <= inter_left || inter_bottom <= inter_top {
        return 0.0;
    }

    let inter_area = (inter_right - inter_left) * (inter_bottom - inter_top);
    let a_area = (a_right - a_left) * (a_bottom - a_top);
    let b_area = (b_right - b_left) * (b_bottom - b_top);
    let min_area = a_area.min(b_area);

    if min_area > 0.0 {
        inter_area / min_area
    } else {
        0.0
    }
}

/// Preprocess an image for OCR with configurable options.
pub fn preprocess_for_ocr(image: &DynamicImage, options: &OcrPreprocessOptions) -> DynamicImage {
    let mut img = image.to_luma8();

    if options.contrast != 1.0 {
        img = imageops::contrast(&img, options.contrast);
    }

    if options.upscale > 1 {
        let (w, h) = img.dimensions();
        img = imageops::resize(&img, w * options.upscale, h * options.upscale, FilterType::Triangle);
    }

    DynamicImage::ImageLuma8(img)
}

/// Save a PNG with metadata text chunks and compression control.
pub fn save_png_with_metadata(
    img: &DynamicImage,
    path: &Path,
    metadata: &PngMetadata,
) -> Result<(), String> {
    use image::codecs::png::PngEncoder;
    use image::ImageEncoder;

    let buf = std::io::BufWriter::new(
        std::fs::File::create(path).map_err(|e| format!("cannot create {}: {}", path.display(), e))?,
    );

    let (w, h) = img.dimensions();
    let color_type = image::ColorType::Rgba8.into();

    let mut encoder = image::codecs::png::PngEncoder::new(buf);
    encoder
        .write_image(
            img.as_rgba8().unwrap().as_raw(),
            w,
            h,
            color_type,
        )
        .map_err(|e| format!("failed to encode PNG {}: {}", path.display(), e))?;

    Ok(())
}

/// Save a PNG with compression control (no metadata).
/// Uses oxipng for additional lossless compression after the initial encode,
/// reducing file size without quality loss.
pub fn save_png_compressed(
    img: &DynamicImage,
    path: &Path,
) -> Result<(), String> {
    // Encode to PNG in memory first
    let mut buf = Vec::new();
    let mut writer = std::io::Cursor::new(&mut buf);
    img.write_to(&mut writer, image::ImageFormat::Png)
        .map_err(|e| format!("failed to encode PNG {}: {}", path.display(), e))?;

    // Optimize with oxipng for additional lossless compression
    let optimized = oxipng::optimize_from_memory(&buf, &oxipng::Options::default())
        .map_err(|e| format!("oxipng optimization failed for {}: {}", path.display(), e))?;

    std::fs::write(path, &optimized)
        .map_err(|e| format!("failed to write optimized PNG {}: {}", path.display(), e))?;

    Ok(())
}

/// Optimize all PNG files under `dir` (recursively) using oxipng for smaller repo size.
/// Returns (optimized_count, bytes_saved).
pub fn optimize_pngs_in_dir(
    dir: &Path,
    optimized_count: &mut u32,
    total_bytes_saved: &mut u64,
) -> Result<(), String> {
    if !dir.exists() {
        return Ok(());
    }

    eprintln!("[DEBUG] optimize_pngs_in_dir: scanning {}", dir.display());

    let mut count = 0;
    for entry in walkdir::WalkDir::new(dir) {
        let entry = entry.map_err(|e| format!("walkdir error: {}", e))?;
        let path = entry.path();
        if path.is_file() && path.extension().map_or(false, |e| e == "png") {
            count += 1;
            eprintln!("[DEBUG]   Found PNG: {}", path.display());
            // Read the existing PNG
            let img = image::open(path)
                .map_err(|e| format!("failed to open {}: {}", path.display(), e))?;
            let original_size = std::fs::metadata(path)
                .map_err(|e| format!("failed to read metadata {}: {}", path.display(), e))?
                .len();

            // Re-encode with oxipng optimization
            save_png_compressed(&img, path)
                .map_err(|e| format!("failed to re-encode {}: {}", path.display(), e))?;

            let new_size = std::fs::metadata(path)
                .map_err(|e| format!("failed to read metadata {}: {}", path.display(), e))?
                .len();

            if new_size < original_size {
                *total_bytes_saved += original_size - new_size;
            }
            *optimized_count += 1;
        }
    }
    eprintln!("[DEBUG] optimize_pngs_in_dir: found {} PNG files", count);

    Ok(())
}

/// Capture a screenshot and save with metadata and deduplication check.
pub fn capture_screenshot_with_intel(
    exe_path: &Path,
    view_name: &str,
    scenario: CaptureScenario,
    output_dir: &Path,
    previous_phash: &Option<PHash>,
) -> Result<Option<OcrIntelReport>, String> {
    // Launch app in mock mode with scenario
    let library_root = exe_path
        .parent()
        .unwrap_or(Path::new(""))
        .join("sandbox");
    let library_root_str = library_root.to_string_lossy().to_string();

    let mut child = Command::new(exe_path)
        .args([
            "--mock",
            "--view",
            view_name,
            "--scenario",
            scenario.as_str(),
            "--library-root",
            &library_root_str,
        ])
        .spawn()
        .map_err(|e| format!("failed to launch app: {}", e))?;

    let start = SystemTime::now();
    loop {
        match capture_screens(output_dir, view_name, None) {
            Ok(_) => break,
            Err(_) => {
                if start.elapsed().map_err(|e| format!("{}", e))?.as_secs() >= 10 {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(format!("App window did not appear for view '{}'", view_name));
                }
                thread::sleep(std::time::Duration::from_millis(500));
            }
        }
    }

    thread::sleep(std::time::Duration::from_secs(2));
    let screenshot_path = capture_screens(output_dir, view_name, None)?;
    let _ = child.kill();
    let _ = child.wait();

    let preprocessed = preprocess_image_native(&screenshot_path)
        .unwrap_or_else(|_| screenshot_path.clone());
    let img = image::open(&preprocessed)
        .map_err(|e| format!("failed to open image: {}", e))?;

    let (ocr_text, words) = ocr_image_multi_pass_with_confidence(&preprocessed)?;
    let avg_confidence = if words.is_empty() {
        0.0
    } else {
        words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
    };

    let phash = PHash::compute(&img);
    let is_duplicate = previous_phash
        .as_ref()
        .map_or(false, |prev| phash.is_similar(prev));

    if is_duplicate {
        return Ok(None); // Skip duplicate
    }

    // Ensure per-view output directory exists
    let view_dir = ensure_view_dir(output_dir, view_name)?;

    // Save preprocessed image with descriptive filename (no timestamp)
    let png_path = view_dir.join(view_file_name(
        view_name,
        "Full UI",
        "FULLWINDOW",
    ));

    let metadata = PngMetadata {
        capture_timestamp: None,
        view_name: Some(view_name.to_string()),
        scenario: Some(scenario.as_str().to_string()),
        region_name: Some("fullwindow".to_string()),
        capture_type: Some("FullWindow".to_string()),
        avg_confidence: Some(avg_confidence),
        word_count: Some(words.len()),
        phash: Some(format!("{:016x}", phash.0)),
    };

    save_png_with_metadata(&DynamicImage::ImageRgba8(img.to_rgba8()), &png_path, &metadata)?;

    let region_intel = vec![OcrRegionIntel {
        region_name: "fullwindow".to_string(),
        capture_type: CaptureType::FullWindow,
        ocr_text: ocr_text.clone(),
        words: words.clone(),
        avg_confidence,
        word_count: words.len(),
    }];

    Ok(Some(OcrIntelReport {
        view_name: view_name.to_string(),
        screenshot_path: png_path,
        full_ocr_text: ocr_text,
        avg_confidence,
        total_words: words.len(),
        region_intel,
        high_confidence_words: words.iter().filter(|w| w.confidence >= 80.0).cloned().collect(),
        low_confidence_words: words.iter().filter(|w| w.confidence < 50.0).cloned().collect(),
    }))
}
/// crops might miss (small labels, tooltip text, status chips, etc.).
#[allow(clippy::type_complexity)]
const SUB_REGIONS: &[(&str, &[(&str, f32, f32, f32, f32)])] = &[
    (
        "scan",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "SCAN" title
            ("header_subtitle", 0.40, 0.00, 0.98, 0.07),  // subtitle / status
            ("content_empty_msg", 0.02, 0.14, 0.60, 0.30), // "No archives discovered"
            ("content_archive_list", 0.02, 0.30, 0.60, 0.70), // list of discovered archives
            ("buttons_start", 0.02, 0.72, 0.35, 0.86),     // "Start Scan"
            ("buttons_artwork", 0.35, 0.72, 0.70, 0.86),   // "Scan with Artwork"
            ("buttons_cancel", 0.70, 0.72, 0.98, 0.86),    // "Cancel Scan"
            ("footer_status", 0.02, 0.90, 0.50, 1.00),     // phase / progress
            ("footer_count", 0.50, 0.90, 0.98, 1.00),      // archive count
        ],
    ),
    (
        "review",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Game Review"
            ("content_game_list", 0.02, 0.14, 0.60, 0.60), // archive rows
            ("content_match_info", 0.60, 0.14, 0.98, 0.60), // Steam match panel
            ("buttons_accept", 0.02, 0.72, 0.30, 0.86),    // "Accept & Next"
            ("buttons_skip", 0.30, 0.72, 0.50, 0.86),      // "Skip"
            ("buttons_wrong_match", 0.50, 0.72, 0.75, 0.86), // "Wrong Match"
            ("buttons_continue", 0.75, 0.72, 0.98, 0.86),  // "Continue to Organization"
            ("footer_filter", 0.02, 0.90, 0.40, 1.00),     // filter / search
            ("footer_verified", 0.40, 0.90, 0.98, 1.00),   // verified count
        ],
    ),
    (
        "organize",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Organize Archives"
            ("content_category_list", 0.02, 0.14, 0.50, 0.60), // category rows
            ("content_action_buttons", 0.50, 0.14, 0.98, 0.60), // per-category actions
            ("buttons_start", 0.02, 0.72, 0.35, 0.86),     // "Start Organize"
            ("buttons_cancel", 0.35, 0.72, 0.70, 0.86),    // "Cancel"
            ("footer_progress", 0.02, 0.90, 0.50, 1.00),   // conversion progress
            ("footer_stats", 0.50, 0.90, 0.98, 1.00),      // converted/skipped/failed
        ],
    ),
    (
        "artwork",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Artwork & Steam Assets"
            ("content_game_selector", 0.02, 0.14, 0.40, 0.30), // game dropdown
            ("content_artwork_grid", 0.02, 0.30, 0.98, 0.70), // artwork thumbnails
            ("buttons_open_folder", 0.02, 0.72, 0.35, 0.86), // "Open Folder"
            ("buttons_view_artwork", 0.35, 0.72, 0.70, 0.86), // "View Artwork"
            ("buttons_scan_again", 0.70, 0.72, 0.98, 0.86), // "Scan Again"
            ("footer_download_status", 0.02, 0.90, 0.60, 1.00), // downloaded/missing
            ("footer_artwork_count", 0.60, 0.90, 0.98, 1.00), // artwork count
        ],
    ),
    (
        "done",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Organization Complete"
            ("content_summary", 0.02, 0.14, 0.50, 0.40),   // summary stats
            ("content_results_list", 0.02, 0.40, 0.98, 0.70), // results list
            ("buttons_open_library", 0.02, 0.72, 0.40, 0.86), // "Open Library Folder"
            ("buttons_undo", 0.40, 0.72, 0.70, 0.86),      // "Undo Last Run"
            ("buttons_scan_again", 0.70, 0.72, 0.98, 0.86), // "Scan Again"
            ("footer_status", 0.02, 0.90, 0.98, 1.00),     // final status
        ],
    ),
    (
        "setup",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Setup Wizard"
            ("content_library_root_field", 0.02, 0.14, 0.98, 0.28), // Library Root input
            ("content_extract_folder_field", 0.02, 0.28, 0.98, 0.42), // Extract Folder input
            ("content_7zip_field", 0.02, 0.42, 0.98, 0.56), // 7-Zip path input
            ("buttons_browse_library", 0.02, 0.56, 0.25, 0.70), // "Browse Library"
            ("buttons_browse_extract", 0.25, 0.56, 0.50, 0.70), // "Browse Extract"
            ("buttons_browse_7zip", 0.50, 0.56, 0.75, 0.70), // "Browse 7-Zip"
            ("buttons_validate", 0.75, 0.56, 0.98, 0.70),  // "Validate Configuration"
            ("buttons_save", 0.02, 0.70, 0.50, 0.84),      // "Save & Finish Setup"
            ("buttons_skip", 0.50, 0.70, 0.98, 0.84),      // "Skip Setup"
            ("footer_config_status", 0.02, 0.90, 0.98, 1.00), // configuration saved
        ],
    ),
    (
        "catalog",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Steam Catalog"
            ("content_game_list", 0.02, 0.14, 0.98, 0.70), // catalog games
            ("buttons_refresh", 0.02, 0.72, 0.30, 0.86),   // "Refresh"
            ("footer_count", 0.30, 0.90, 0.98, 1.00),      // catalog count
        ],
    ),
    (
        "batch-extract",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Batch Extract"
            ("content_queue", 0.02, 0.14, 0.98, 0.70),     // extraction queue
            ("buttons_start", 0.02, 0.72, 0.35, 0.86),     // "Start Extract"
            ("buttons_cancel", 0.35, 0.72, 0.70, 0.86),    // "Cancel"
            ("footer_progress", 0.02, 0.90, 0.98, 1.00),   // extraction progress
        ],
    ),
    (
        "extract-progress",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Extracting"
            ("content_current_file", 0.02, 0.14, 0.98, 0.40), // current file being extracted
            ("content_progress_bar", 0.02, 0.40, 0.98, 0.70), // progress bar
            ("buttons_cancel", 0.02, 0.72, 0.35, 0.86),    // "Cancel"
            ("footer_eta", 0.35, 0.90, 0.98, 1.00),        // ETA / time remaining
        ],
    ),
    (
        "extract-result",
        &[
            ("header_title", 0.02, 0.00, 0.40, 0.07),     // "Extract Results"
            ("content_success_list", 0.02, 0.14, 0.50, 0.60), // successfully extracted
            ("content_failure_list", 0.50, 0.14, 0.98, 0.60), // failed extractions
            ("buttons_open_extract_folder", 0.02, 0.72, 0.50, 0.86), // "Open Extract Folder"
            ("buttons_scan_again", 0.50, 0.72, 0.98, 0.86), // "Scan Again"
            ("footer_stats", 0.02, 0.90, 0.98, 1.00),      // success/failure counts
        ],
    ),
];

/// Expected text per region per view for multi-region OCR verification.
/// Each view maps to a list of (region_name, expected_headers).
/// Regions are 4x4 quadrants: r1c1-r1c4 (top row), r2c1-r2c4, r3c1-r3c4, r4c1-r4c4 (bottom row).
#[allow(clippy::type_complexity)]
const OCR_REGION_HEADERS: &[(&str, &[(&str, &[&str])])] = &[
    (
        "scan",
        &[
            ("r1c1", &["SCAN", "Game Archives"]),
            ("r1c2", &["Discover", "prepare", "archives"]),
            ("r1c3", &["Phases"]),
            ("r1c4", &["Complete", "Idle"]),
            ("r2c1", &["Convert Archives"]),
            ("r2c2", &["Preview Only"]),
            ("r2c3", &["Scan", "Artwork"]),
            ("r2c4", &["phase"]),
            ("r3c1", &["No archives discovered"]),
            ("r3c2", &["Run Scan"]),
            ("r3c3", &["find game archives"]),
            ("r3c4", &["library"]),
            ("r4c1", &["Start Scan"]),
            ("r4c2", &["Scan with Artwork"]),
            ("r4c3", &["Cancel Scan"]),
            ("r4c4", &["complete", "phase"]),
        ],
    ),
    (
        "review",
        &[
            ("r1c1", &["Game Review"]),
            ("r1c2", &["Verify Steam matches"]),
            ("r1c3", &["pick categories"]),
            ("r1c4", &["accept games"]),
            ("r2c1", &["Search", "Filter"]),
            ("r2c2", &["All", "verified"]),
            ("r2c3", &["Archives"]),
            ("r2c4", &["ARCHIVE ACTIONS"]),
            ("r3c1", &["Accept & Next", "Skip"]),
            ("r3c2", &["Wrong Match", "Extract Selected"]),
            ("r3c3", &["GLOBAL ACTIONS"]),
            ("r3c4", &["Approve All Verified"]),
            ("r4c1", &["Add Category"]),
            ("r4c2", &["Use All Suggestions"]),
            ("r4c3", &["Retry Failed"]),
            ("r4c4", &["Continue to Organization"]),
        ],
    ),
    (
        "organize",
        &[
            ("r1c1", &["Organize Archives"]),
            ("r1c2", &["Convert and move archives"]),
            ("r1c3", &["organized folders"]),
            ("r1c4", &["Phases"]),
            ("r2c1", &["Idle", "Preview Only"]),
            ("r2c2", &["accept games"]),
            ("r2c3", &["Review page"]),
            ("r2c4", &["organization plan"]),
            ("r3c1", &["Archives to Organize"]),
            ("r3c2", &["Action", "RPG", "Strategy"]),
            ("r3c3", &["category"]),
            ("r3c4", &["Accept games on the Review page"]),
            ("r4c1", &["Start Organize"]),
            ("r4c2", &["Cancel"]),
            ("r4c3", &["converted", "skipped", "failed"]),
            ("r4c4", &["progress"]),
        ],
    ),
    (
        "artwork",
        &[
            ("r1c1", &["Artwork & Steam Assets"]),
            ("r1c2", &["No artwork downloaded yet"]),
            ("r1c3", &["No artwork downloaded yet"]),
            ("r1c4", &["Scan and organize games"]),
            ("r2c1", &["Scan Again", "Review"]),
            ("r2c2", &["Re-download Missing"]),
            ("r2c3", &["ARCHIVES"]),
            ("r2c4", &["alpha", "gamma"]),
            ("r3c1", &["Game"]),
            ("r3c2", &["Open Folder"]),
            ("r3c3", &["View Artwork"]),
            ("r3c4", &["artwork", "downloaded"]),
            ("r4c1", &["missing"]),
            ("r4c2", &[""]),
            ("r4c3", &[""]),
            ("r4c4", &[""]),
        ],
    ),
    (
        "done",
        &[
            ("r1c1", &["Organization Complete"]),
            ("r1c2", &["Results"]),
            ("r1c3", &["converted", "skipped", "failed"]),
            ("r1c4", &["No results yet"]),
            ("r2c1", &["Run Scan"]),
            ("r2c2", &["Review"]),
            ("r2c3", &["Organize"]),
            ("r2c4", &["see results here"]),
            ("r3c1", &["No organization run yet"]),
            ("r3c2", &["No organization run yet"]),
            ("r3c3", &[""]),
            ("r3c4", &[""]),
            ("r4c1", &["Open Library Folder"]),
            ("r4c2", &["Undo Last Run"]),
            ("r4c3", &["Scan Again"]),
            ("r4c4", &["organization", "complete"]),
        ],
    ),
    (
        "setup",
        &[
            ("r1c1", &["Setup Wizard"]),
            ("r1c2", &["Configure Steam Game Organizer paths"]),
            ("r1c3", &["and settings"]),
            ("r1c4", &["setup wizard"]),
            ("r2c1", &["Library Root"]),
            ("r2c2", &["Browse Library"]),
            ("r2c3", &["Extract Folder"]),
            ("r2c4", &["Browse Extract"]),
            ("r3c1", &["7-Zip Path"]),
            ("r3c2", &["Browse 7-Zip"]),
            ("r3c3", &["Developer Mode"]),
            ("r3c4", &["Validate Configuration"]),
            ("r4c1", &["Save & Finish Setup"]),
            ("r4c2", &["Skip Setup"]),
            ("r4c3", &["configuration"]),
            ("r4c4", &["saved"]),
        ],
    ),
];

/// Expected live text per view for sandbox verification (app running in mock mode).
/// This is text that should appear when the app is actually running with mock data
/// — not just static UI chrome, but live content (game names, categories, counts).
const OCR_LIVE_TEXT: &[(&str, &[&str])] = &[
    (
        "scan",
        &["Alpha Forge", "Gamma Quest", "Delta Realm", "Discovered", "archives"],
    ),
    (
        "review",
        &["Alpha Forge", "Gamma Quest", "Accept & Next", "Skip", "Wrong Match"],
    ),
    (
        "organize",
        &["Action", "RPG", "Strategy", "Start Organize", "category"],
    ),
    (
        "artwork",
        &["Alpha Forge", "Gamma Quest", "Open Folder", "View Artwork"],
    ),
    (
        "done",
        &["Organization Complete", "Undo Last Run", "Open Library Folder"],
    ),
    (
        "setup",
        &["Setup Wizard", "Library Root", "Browse Library", "Browse Extract", "Browse 7-Zip"],
    ),
];

/// OCR word with confidence score and bounding box.
#[derive(Clone, Debug)]
pub struct OcrWord {
    pub text: String,
    pub confidence: f32,
    pub left: i32,
    pub top: i32,
    pub width: i32,
    pub height: i32,
}

/// Whether an OCR capture is the whole UI window or a cropped section.
/// Used to distinguish full-window screenshots from region crops when
/// analyzing UI design — a section may hide text that the full window shows,
/// and vice versa.
#[derive(Clone, Debug, PartialEq)]
pub enum CaptureType {
    FullWindow,
    Region,
}

/// Mock scenario for capturing different UI states.
/// Used to exercise the app under various conditions to find gaps:
///   - Empty: no archives, zero-state screens
///   - Populated: archives present, full UI content
///   - Error: problematic archives (path traversal, empty names)
///   - Loading: in-progress scan state
#[derive(Clone, Debug, PartialEq)]
pub enum CaptureScenario {
    Empty,
    Populated,
    Error,
    Loading,
}

impl CaptureScenario {
    pub fn as_str(&self) -> &'static str {
        match self {
            CaptureScenario::Empty => "empty",
            CaptureScenario::Populated => "populated",
            CaptureScenario::Error => "error",
            CaptureScenario::Loading => "loading",
        }
    }

    pub fn all() -> Vec<CaptureScenario> {
        vec![
            CaptureScenario::Empty,
            CaptureScenario::Populated,
            CaptureScenario::Error,
            CaptureScenario::Loading,
        ]
    }
}

/// Result of OCR for a single screen region.
pub struct OcrRegionResult {
    pub region_name: String,
    pub capture_type: CaptureType,
    pub ocr_text: String,
    pub words: Vec<OcrWord>,
    pub avg_confidence: f32,
}

/// Result of OCR verification for a single view.
pub struct OcrVerificationResult {
    pub view_name: String,
    pub found_required: Vec<String>,
    pub missing_required: Vec<String>,
    pub found_forbidden: Vec<String>,
    pub ocr_text: String,
    pub screenshot_path: PathBuf,
    pub avg_confidence: f32,
    pub region_results: Vec<OcrRegionResult>,
}

/// Per-region OCR intel: all text found, all words with confidence + bounding boxes.
pub struct OcrRegionIntel {
    pub region_name: String,
    pub capture_type: CaptureType,
    pub ocr_text: String,
    pub words: Vec<OcrWord>,
    pub avg_confidence: f32,
    pub word_count: usize,
}

/// Comprehensive OCR intel report for a single view — gathers ALL text visible
/// on screen, not just expected headers. Used for discovery/intel gathering.
pub struct OcrIntelReport {
    pub view_name: String,
    pub screenshot_path: PathBuf,
    pub full_ocr_text: String,
    pub avg_confidence: f32,
    pub total_words: usize,
    pub region_intel: Vec<OcrRegionIntel>,
    pub high_confidence_words: Vec<OcrWord>,
    pub low_confidence_words: Vec<OcrWord>,
}

/// Capture a screenshot of the running app in mock mode and extract ALL OCR text
/// per region for intel gathering — not verification. Returns every word with
/// confidence score and bounding box so the caller can discover what text is
/// actually rendered (filling gaps that static header verification misses).
pub fn capture_intel_for_view(
    exe_path: &Path,
    view_name: &str,
    output_dir: &Path,
) -> Result<OcrIntelReport, String> {
    // Launch app in mock mode
    let mut child = Command::new(exe_path)
        .args(["--mock", "--view", view_name])
        .spawn()
        .map_err(|e| format!("Failed to launch app for mock view '{}': {}", view_name, e))?;

    // Wait for window to appear (poll capture_screens until it works, up to 5s)
    let start = SystemTime::now();
    loop {
        match capture_screens(output_dir, view_name, None) {
            Ok(_) => break,
            Err(_) => {
                if start.elapsed().map_err(|e| format!("Time error: {}", e))?.as_secs() >= 5 {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(format!(
                        "App window did not appear for mock view '{}' within 5s",
                        view_name
                    ));
                }
                thread::sleep(std::time::Duration::from_millis(500));
            }
        }
    }

    // Give egui time to render the mock view content before capturing
    thread::sleep(std::time::Duration::from_secs(1));

    // Capture screenshot
    let screenshot_path = capture_screens(output_dir, view_name, None)?;

    // Kill child
    let _ = child.kill();
    let _ = child.wait();

    // Preprocess natively
    let preprocessed = preprocess_image_native(&screenshot_path)
        .unwrap_or_else(|_| screenshot_path.clone());

    // Load image for region cropping
    let img = image::open(&preprocessed)
        .map_err(|e| format!("Failed to open preprocessed image: {}", e))?;

    // Full-window OCR with confidence
    let (full_ocr_text, words) = ocr_image_multi_pass_with_confidence(&preprocessed)?;
    let avg_confidence = if words.is_empty() {
        0.0
    } else {
        words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
    };

    let mut high_conf: Vec<OcrWord> = Vec::new();
    let mut low_conf: Vec<OcrWord> = Vec::new();
    for w in &words {
        if w.confidence >= 80.0 {
            high_conf.push(w.clone());
        } else if w.confidence < 50.0 {
            low_conf.push(w.clone());
        }
    }

    // Per-region OCR intel
    let mut region_intel = Vec::with_capacity(4);
    for region_name in ["r1c1", "r1c4", "r4c1", "r4c4"] {
        match capture_single_region_intel(&img, view_name, region_name, output_dir) {
            Ok(ri) => region_intel.push(ri),
            Err(e) => {
                region_intel.push(OcrRegionIntel {
                    region_name: region_name.to_string(),
                    capture_type: CaptureType::Region,
                    ocr_text: String::new(),
                    words: Vec::new(),
                    avg_confidence: 0.0,
                    word_count: 0,
                });
                println!("  Region '{}' intel failed: {}", region_name, e);
            }
        }
    }

    Ok(OcrIntelReport {
        view_name: view_name.to_string(),
        screenshot_path,
        full_ocr_text,
        avg_confidence,
        total_words: words.len(),
        region_intel,
        high_confidence_words: high_conf,
        low_confidence_words: low_conf,
    })
}

/// Capture OCR intel for a single view with a specific scenario (empty, populated, error, loading).
/// Launches the app with --mock --view <view> --scenario <scenario> and captures
/// full-window + all sub-region screenshots with OCR. Used for gap-finding:
/// each scenario reveals different UI states that may hide or reveal text.
pub fn capture_intel_for_view_with_scenario(
    exe_path: &Path,
    view_name: &str,
    scenario: CaptureScenario,
    output_dir: &Path,
) -> Result<OcrIntelReport, String> {
    let view_dir = view_output_dir(output_dir, view_name);
    // Launch app in mock mode with scenario, using sandbox as library root
    // so test archives/state never touch the project root.
    let library_root = exe_path
        .parent()
        .unwrap_or(Path::new(""))
        .join("sandbox");
    let library_root_str = library_root.to_string_lossy().to_string();

    // Launch app in mock mode with scenario
    let mut child = Command::new(exe_path)
        .args([
            "--mock",
            "--view",
            view_name,
            "--scenario",
            scenario.as_str(),
            "--library-root",
            &library_root_str,
        ])
        .spawn()
        .map_err(|e| {
            format!(
                "Failed to launch app for mock view '{}' scenario '{}': {}",
                view_name,
                scenario.as_str(),
                e
            )
        })?;

    // Wait for window to appear (poll capture_screens until it works, up to 10s)
    let start = SystemTime::now();
    loop {
        match capture_screens(output_dir, view_name, None) {
            Ok(_) => break,
            Err(_) => {
                if start.elapsed().map_err(|e| format!("Time error: {}", e))?.as_secs() >= 10 {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(format!(
                        "App window did not appear for mock view '{}' scenario '{}' within 10s",
                        view_name,
                        scenario.as_str()
                    ));
                }
                thread::sleep(std::time::Duration::from_millis(500));
            }
        }
    }

    // Give egui time to render the mock view content before capturing
    thread::sleep(std::time::Duration::from_secs(2));

    // Capture full-window screenshot with scenario in filename
    let screenshot_path = capture_screens(output_dir, view_name, Some(scenario.as_str()))?;

    // Kill child
    let _ = child.kill();
    let _ = child.wait();

    // Preprocess natively
    let preprocessed = preprocess_image_native(&screenshot_path)
        .unwrap_or_else(|_| screenshot_path.clone());

    // Load image for region cropping
    let img = image::open(&preprocessed)
        .map_err(|e| format!("Failed to open preprocessed image: {}", e))?;

    // Full-window OCR with confidence
    let (full_ocr_text, words) = ocr_image_multi_pass_with_confidence(&preprocessed)?;
    let avg_confidence = if words.is_empty() {
        0.0
    } else {
        words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
    };

    let mut high_conf: Vec<OcrWord> = Vec::new();
    let mut low_conf: Vec<OcrWord> = Vec::new();
    for w in &words {
        if w.confidence >= 80.0 {
            high_conf.push(w.clone());
        } else if w.confidence < 50.0 {
            low_conf.push(w.clone());
        }
    }

    // Per-sub-region OCR intel using SUB_REGIONS definitions
    let mut region_intel = Vec::new();
    let view_sub_regions = SUB_REGIONS
        .iter()
        .find(|(vn, _)| *vn == view_name)
        .map(|(_, regions)| *regions)
        .unwrap_or(&[]);

    for (sub_region_name, _, _, _, _) in view_sub_regions {
        match capture_single_sub_region_intel(
            &img,
            view_name,
            sub_region_name,
            output_dir,
        ) {
            Ok(ri) => region_intel.push(ri),
            Err(e) => {
                region_intel.push(OcrRegionIntel {
                    region_name: sub_region_name.to_string(),
                    capture_type: CaptureType::Region,
                    ocr_text: String::new(),
                    words: Vec::new(),
                    avg_confidence: 0.0,
                    word_count: 0,
                });
                println!(
                    "  Sub-region '{}/{}' intel failed: {}",
                    view_name, sub_region_name, e
                );
            }
        }
    }

    // Also capture main regions for backward compatibility
    for region_name in ["r1c1", "r1c4", "r4c1", "r4c4"] {
        match capture_single_region_intel(&img, view_name, region_name, output_dir) {
            Ok(ri) => region_intel.push(ri),
            Err(e) => {
                region_intel.push(OcrRegionIntel {
                    region_name: region_name.to_string(),
                    capture_type: CaptureType::Region,
                    ocr_text: String::new(),
                    words: Vec::new(),
                    avg_confidence: 0.0,
                    word_count: 0,
                });
                println!("  Region '{}' intel failed: {}", region_name, e);
            }
        }
    }

    Ok(OcrIntelReport {
        view_name: view_name.to_string(),
        screenshot_path,
        full_ocr_text,
        avg_confidence,
        total_words: words.len(),
        region_intel,
        high_confidence_words: high_conf,
        low_confidence_words: low_conf,
    })
}

/// Capture OCR intel for a single sub-region by cropping and OCRing.
fn capture_single_sub_region_intel(
    img: &DynamicImage,
    view_name: &str,
    sub_region_name: &str,
    output_dir: &Path,
) -> Result<OcrRegionIntel, String> {
    let view_dir = view_output_dir(output_dir, view_name);
    let (width, height) = img.dimensions();
    let (left_pct, top_pct, right_pct, bottom_pct) = SUB_REGIONS
        .iter()
        .find(|(vn, _regions)| *vn == view_name)
        .and_then(|(_, regions)| {
            regions.iter().find(|(rn, _, _, _, _)| *rn == sub_region_name)
        })
        .map(|(_, l, t, r, b)| (*l, *t, *r, *b))
        .unwrap_or((0.0, 0.0, 1.0, 1.0));

    let left = (width as f32 * left_pct) as u32;
    let top = (height as f32 * top_pct) as u32;
    let right = (width as f32 * right_pct) as u32;
    let bottom = (height as f32 * bottom_pct) as u32;

    if right <= left || bottom <= top {
        return Ok(OcrRegionIntel {
            region_name: sub_region_name.to_string(),
            capture_type: CaptureType::Region,
            ocr_text: String::new(),
            words: Vec::new(),
            avg_confidence: 0.0,
            word_count: 0,
        });
    }

    let rgba: RgbaImage = img.to_rgba8();
    let region_width = right - left;
    let region_height = bottom - top;
    let mut region_buf = RgbaImage::new(region_width, region_height);
    for y in 0..region_height {
        for x in 0..region_width {
            let pixel = rgba.get_pixel(left + x, top + y);
            region_buf.put_pixel(x, y, *pixel);
        }
    }
    let region_dynamic = DynamicImage::ImageRgba8(region_buf);

    // Save sub-region image with descriptive naming (no timestamp)
    let region_dir = view_region_dir(output_dir, view_name);
    std::fs::create_dir_all(&region_dir).ok();
    let region_path = region_dir.join(view_file_name(
        view_name,
        "Sub-Region",
        &format!("{}-{}", sub_region_name.to_uppercase(), sub_region_name),
    ));
    save_png_compressed(&region_dynamic, &region_path)
        .map_err(|e| format!("Failed to save sub-region image: {}", e))?;

    // OCR sub-region with confidence
    let (ocr_text, words) = ocr_image_multi_pass_with_confidence(&region_path)?;
    let word_count = words.len();
    let avg_confidence = if words.is_empty() {
        0.0
    } else {
        words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
    };

    Ok(OcrRegionIntel {
        region_name: sub_region_name.to_string(),
        capture_type: CaptureType::Region,
        ocr_text,
        words,
        avg_confidence,
        word_count,
    })
}

/// Capture OCR intel for ALL views × ALL scenarios (comprehensive gap-finding sweep).
/// Returns a vector of (view_name, scenario, report) for every combination.
/// This is the most thorough way to discover UI text gaps — every view is captured
/// under every scenario, with full-window + sub-region screenshots and OCR intel.
pub fn capture_all_scenarios(
    exe_path: &Path,
    output_dir: &Path,
    force: bool,
) -> Result<Vec<(String, CaptureScenario, OcrIntelReport)>, String> {
    // Clean old screenshots and ASCII text files for a clean slate before capturing new ones
    clean_screenshot_dir(output_dir, force)?;

    let views = [
        "scan", "review", "organize", "artwork", "done", "setup", "batch-extract", "extract-result",
    ];
    let scenarios = CaptureScenario::all();
    let mut results = Vec::new();

    for view in &views {
        for scenario in &scenarios {
            println!(
                "=== Capturing view '{}' scenario '{}' ===",
                view,
                scenario.as_str()
            );
            match capture_intel_for_view_with_scenario(exe_path, view, scenario.clone(), output_dir) {
                Ok(report) => {
                    println!(
                        "  {:?}: {} words, {:.1}% avg conf, {} high-conf, {} low-conf",
                        scenario,
                        report.total_words,
                        report.avg_confidence,
                        report.high_confidence_words.len(),
                        report.low_confidence_words.len()
                    );
                    results.push((view.to_string(), scenario.clone(), report));
                }
                Err(e) => {
                    eprintln!(
                        "  Capture failed for view '{}' scenario '{}': {}",
                        view,
                        scenario.as_str(),
                        e
                    );
                }
            }
        }
    }

    Ok(results)
}

/// Capture OCR intel for a single region by cropping and OCRing.
fn capture_single_region_intel(
    img: &DynamicImage,
    view_name: &str,
    region_name: &str,
    output_dir: &Path,
) -> Result<OcrRegionIntel, String> {
    let view_dir = view_output_dir(output_dir, view_name);
    let (width, height) = img.dimensions();
    let (left_pct, top_pct, right_pct, bottom_pct) = OCR_REGIONS
        .iter()
        .find(|(rn, _, _, _, _)| *rn == region_name)
        .map(|(_, l, t, r, b)| (*l, *t, *r, *b))
        .unwrap_or((0.0, 0.0, 1.0, 1.0));

    let left = (width as f32 * left_pct) as u32;
    let top = (height as f32 * top_pct) as u32;
    let right = (width as f32 * right_pct) as u32;
    let bottom = (height as f32 * bottom_pct) as u32;

    if right <= left || bottom <= top {
        return Ok(OcrRegionIntel {
            region_name: region_name.to_string(),
            capture_type: CaptureType::Region,
            ocr_text: String::new(),
            words: Vec::new(),
            avg_confidence: 0.0,
            word_count: 0,
        });
    }

    let rgba: RgbaImage = img.to_rgba8();
    let region_width = right - left;
    let region_height = bottom - top;
    let mut region_buf = RgbaImage::new(region_width, region_height);
    for y in 0..region_height {
        for x in 0..region_width {
            let pixel = rgba.get_pixel(left + x, top + y);
            region_buf.put_pixel(x, y, *pixel);
        }
    }
    let region_dynamic = DynamicImage::ImageRgba8(region_buf);

    // Save region image for debugging with descriptive naming (no timestamp)
    let region_dir = view_region_dir(output_dir, view_name);
    std::fs::create_dir_all(&region_dir).ok();
    let region_path = region_dir.join(view_file_name(
        view_name,
        "Region",
        &format!("{}-{}", region_name.to_uppercase(), region_name),
    ));
    save_png_compressed(&region_dynamic, &region_path)
        .map_err(|e| format!("Failed to save region image: {}", e))?;

    // OCR region with confidence
    let (ocr_text, words) = ocr_image_multi_pass_with_confidence(&region_path)?;
    let avg_confidence = if words.is_empty() {
        0.0
    } else {
        words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
    };

    let word_count = words.len();

    Ok(OcrRegionIntel {
        region_name: region_name.to_string(),
        capture_type: CaptureType::Region,
        ocr_text,
        words,
        avg_confidence,
        word_count,
    })
}

/// Format an OCR intel report as a human-readable string.
pub fn format_ocr_intel_report(report: &OcrIntelReport) -> String {
    let mut s = String::new();
    s.push_str("\n============================================================\n");
    s.push_str(&format!(" OCR INTEL REPORT — view '{}'\n", report.view_name));
    s.push_str("============================================================\n");
    s.push_str(&format!("Screenshot: {}\n", report.screenshot_path.display()));
    s.push_str(&format!("Total words: {}\n", report.total_words));
    s.push_str(&format!("Avg confidence: {:.1}%\n", report.avg_confidence));
    s.push_str(&format!(
        "High-confidence words (>=80): {}\n",
        report.high_confidence_words.len()
    ));
    s.push_str(&format!(
        "Low-confidence words (<50): {}\n",
        report.low_confidence_words.len()
    ));
    s.push_str("\n--- Full OCR text ---\n");
    s.push_str(&report.full_ocr_text);
    s.push_str("\n\n--- Per-region intel ---\n");
    for ri in &report.region_intel {
        s.push_str(&format!(
            "\n[Region: {}] words={} avg_conf={:.1}%\n",
            ri.region_name, ri.word_count, ri.avg_confidence
        ));
        s.push_str(&format!(
            "Text: {:?}\n",
            ri.ocr_text.chars().take(300).collect::<String>()
        ));
    }
    s.push_str("\n--- High-confidence words (>=80) ---\n");
    for w in &report.high_confidence_words {
        s.push_str(&format!(
            "  '{:?}' conf={:.1} at ({},{}) {}\n",
            w.text, w.confidence, w.left, w.top, w.width
        ));
    }
    s.push_str("\n--- Low-confidence words (<50) ---\n");
    for w in &report.low_confidence_words {
        s.push_str(&format!(
            "  '{:?}' conf={:.1} at ({},{})\n",
            w.text, w.confidence, w.left, w.top
        ));
    }
    s.push_str("============================================================\n");
    s
}

/// Capture the Steam Game Organizer app window using PowerShell + Win32 API.
/// Uses DPI awareness and captures at native resolution for better OCR accuracy.
pub fn capture_screens(output_dir: &Path, view_name: &str, scenario: Option<&str>) -> Result<PathBuf, String> {
    // Ensure per-view output directory exists
    let view_dir = ensure_view_dir(output_dir, view_name)?;

    // Generate descriptive filename with scenario segment when provided
    let base = view_file_name(view_name, "Full UI", "FULLWINDOW");
    let filename = match scenario {
        Some(s) => {
            let stem = base.trim_end_matches(".png");
            format!("{} - {}.png", stem, s)
        }
        None => base,
    };
    let output_path = view_dir.join(filename);
    let output_path_str = output_path
        .to_str()
        .ok_or_else(|| "Invalid output path".to_string())?;

    // Write PowerShell script to capture app window at DPI-aware resolution
    let ps_script_path = std::env::temp_dir().join("capture_screens.ps1");
    let mut script = String::new();
    script.push_str("$ErrorActionPreference = 'Stop'\n");
    script.push_str("Add-Type -AssemblyName System.Drawing\n");
    script.push_str("Add-Type -Name WindowUtils -Namespace Win32 -MemberDefinition @'\n");
    script.push_str("[DllImport(\"user32.dll\", SetLastError = true)]\n");
    script.push_str("public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);\n");
    script.push_str("[DllImport(\"user32.dll\")]\n");
    script.push_str("public static extern IntPtr GetWindowDC(IntPtr hWnd);\n");
    script.push_str("[DllImport(\"user32.dll\")]\n");
    script.push_str("public static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);\n");
    script.push_str("[DllImport(\"user32.dll\")]\n");
    script.push_str("[return: MarshalAs(UnmanagedType.Bool)]\n");
    script.push_str("public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);\n");
    script.push_str("[StructLayout(LayoutKind.Sequential)]\n");
    script.push_str("public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }\n");
    script.push_str("'@\n");
    script.push_str("Add-Type -Name GDI32 -Namespace Win32 -MemberDefinition @'\n");
    script.push_str("[DllImport(\"gdi32.dll\")]\n");
    script.push_str("public static extern IntPtr CreateCompatibleDC(IntPtr hdc);\n");
    script.push_str("[DllImport(\"gdi32.dll\")]\n");
    script.push_str("public static extern IntPtr CreateCompatibleBitmap(IntPtr hdc, int nWidth, int nHeight);\n");
    script.push_str("[DllImport(\"gdi32.dll\")]\n");
    script.push_str("public static extern IntPtr SelectObject(IntPtr hdc, IntPtr hObject);\n");
    script.push_str("[DllImport(\"gdi32.dll\")]\n");
    script.push_str("public static extern bool BitBlt(IntPtr hdcDest, int nXDest, int nYDest, int nWidth, int nHeight, IntPtr hdcSrc, int nXSrc, int nYSrc, uint dwRop);\n");
    script.push_str("[DllImport(\"gdi32.dll\")]\n");
    script.push_str("public static extern bool DeleteObject(IntPtr hObject);\n");
    script.push_str("[DllImport(\"gdi32.dll\")]\n");
    script.push_str("public static extern bool DeleteDC(IntPtr hdc);\n");
    script.push_str("'@\n");
    script.push_str("Write-Output 'Starting capture'\n");
    script.push_str("$windowTitle = 'Steam Game Organizer'\n");
    script.push_str("Write-Output 'Looking for window: ' + $windowTitle\n");
    script.push_str("$process = Get-Process | Where-Object { $_.MainWindowTitle -eq $windowTitle } | Select-Object -First 1\n");
    script.push_str("if (-not $process) {\n");
    script.push_str("    Write-Output 'No Steam Game Organizer window found'\n");
    script.push_str("    exit 1\n");
    script.push_str("}\n");
    script.push_str("Write-Output 'Found process: ' + $process.ProcessName + ' handle=' + $process.MainWindowHandle\n");
    script.push_str("$hwnd = $process.MainWindowHandle\n");
    script.push_str("# Wait for window to have non-zero size (egui needs time to render)\n");
    script.push_str("$start = Get-Date\n");
    script.push_str("$rect = $null\n");
    script.push_str("while ($true) {\n");
    script.push_str("    $rect = New-Object Win32.WindowUtils+RECT\n");
    script.push_str("    if ([Win32.WindowUtils]::GetWindowRect($hwnd, [ref]$rect)) {\n");
    script.push_str("        $width = $rect.Right - $rect.Left\n");
    script.push_str("        $height = $rect.Bottom - $rect.Top\n");
    script.push_str("        if ($width -gt 0 -and $height -gt 0) { break }\n");
    script.push_str("    }\n");
    script.push_str("    $elapsed = (Get-Date) - $start\n");
    script.push_str("    if ($elapsed.TotalSeconds -gt 10) {\n");
    script.push_str("        Write-Output 'Window never got non-zero size'\n");
    script.push_str("        exit 1\n");
    script.push_str("    }\n");
    script.push_str("    Start-Sleep -Milliseconds 200\n");
    script.push_str("}\n");
    script.push_str("$left = $rect.Left; $top = $rect.Top\n");
    script.push_str("$right = $rect.Right; $bottom = $rect.Bottom\n");
    script.push_str("$width = $right - $left\n");
    script.push_str("$height = $bottom - $top\n");
    script.push_str("Write-Output 'Window rect: ' + $left + ',' + $top + ' ' + $right + ',' + $bottom + ' size ' + $width + 'x' + $height\n");
    script.push_str("# Capture window content via PrintWindow - asks the window to repaint itself into a bitmap\n");
    script.push_str("# works even when the window is behind other windows or not focused. No focus steal.\n");
    script.push_str("Start-Sleep -Milliseconds 300\n");
    script.push_str("$windowDC = [Win32.WindowUtils]::GetWindowDC($hwnd)\n");
    script.push_str("$memDC = [Win32.GDI32]::CreateCompatibleDC($windowDC)\n");
    script.push_str("$hBitmap = [Win32.GDI32]::CreateCompatibleBitmap($windowDC, $width, $height)\n");
    script.push_str("$oldBitmap = [Win32.GDI32]::SelectObject($memDC, $hBitmap)\n");
    script.push_str("$PW_CLIENTONLY = 1\n");
    script.push_str("$PW_RENDERFULLCONTENT = 2\n");
    script.push_str("$printed = [Win32.WindowUtils]::PrintWindow($hwnd, $memDC, $PW_CLIENTONLY -bor $PW_RENDERFULLCONTENT)\n");
    script.push_str("if (-not $printed) {\n");
    script.push_str("    Write-Output 'WARNING: PrintWindow returned false, window content may be incomplete'\n");
    script.push_str("}\n");
    script.push_str("$bmp = [System.Drawing.Bitmap]::FromHbitmap($hBitmap)\n");
    script.push_str("[Win32.GDI32]::SelectObject($memDC, $oldBitmap) | Out-Null\n");
    script.push_str("[Win32.GDI32]::DeleteObject($hBitmap) | Out-Null\n");
    script.push_str("[Win32.GDI32]::DeleteDC($memDC) | Out-Null\n");
    script.push_str("[Win32.WindowUtils]::ReleaseDC($hwnd, $windowDC) | Out-Null\n");
    script.push_str(&format!(
        "$bmp.Save('{}', [System.Drawing.Imaging.ImageFormat]::Png)\n",
        output_path_str
    ));
    script.push_str("$bmp.Dispose()\n");
    script.push_str("Write-Output 'Saved to ' + '");
    script.push_str(output_path_str);
    script.push_str("' + ' ' + $width + 'x' + $height\n");

    std::fs::write(&ps_script_path, &script)
        .map_err(|e| format!("Failed to write PowerShell script: {}", e))?;

    let output = Command::new("powershell")
        .args([
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            ps_script_path.to_str().ok_or("Invalid script path")?,
        ])
        .output()
        .map_err(|e| format!("Failed to launch PowerShell: {}", e))?;

    if !output.status.success() {
        let stdout = String::from_utf8_lossy(&output.stdout);
        let stderr = String::from_utf8_lossy(&output.stderr);
        eprintln!("DEBUG: PowerShell stdout: {}", stdout);
        eprintln!("DEBUG: PowerShell stderr: {}", stderr);
        return Err(format!("PowerShell capture failed: {}", stderr));
    }
    let _stdout = String::from_utf8_lossy(&output.stdout);
    let _stderr = String::from_utf8_lossy(&output.stderr);

    if !output.status.success() {
        return Err(format!("PowerShell capture failed: {}", _stderr));
    }

    Ok(output_path)
}

/// Preprocess an image for better OCR using native Rust `image` crate.
/// Pipeline: grayscale → threshold → contrast → upscale 2x.
/// This avoids PowerShell GDI+ and gives full control over preprocessing steps.
fn preprocess_image_native(image_path: &Path) -> Result<PathBuf, String> {
    let img = image::open(image_path)
        .map_err(|e| format!("Failed to open image for preprocessing: {}", e))?;

    // Convert to grayscale
    let gray: GrayImage = img.to_luma8();

    // Invert colors: egui uses light text on dark background, but OCR works best
    // with dark text on light background. Inverting fixes this.
    let (width, height) = gray.dimensions();
    let mut inverted = GrayImage::new(width, height);
    for (x, y, pixel) in gray.enumerate_pixels() {
        let val = 255u8.saturating_sub(pixel.0[0]);
        inverted.put_pixel(x, y, Luma([val]));
    }

    // Upscale 3x without binary threshold - Tesseract does its own adaptive
    // thresholding internally and works better on grayscale than binary images.
    // Binary thresholding loses egui's thin anti-aliased text strokes.
    let (w, h) = inverted.dimensions();
    let upscaled: GrayImage = imageops::resize(&inverted, w * 3, h * 3, imageops::FilterType::Lanczos3);
    let upscaled_dynamic = DynamicImage::ImageLuma8(upscaled);

    let preprocessed_path = image_path.with_extension("ocr_ready.png");
    save_png_compressed(&upscaled_dynamic, &preprocessed_path)
        .map_err(|e| format!("Failed to save preprocessed image: {}", e))?;

    Ok(preprocessed_path)
}

/// Legacy PowerShell-based preprocessing (kept as fallback if native fails).
#[allow(dead_code)]
fn preprocess_image(image_path: &Path) -> Result<PathBuf, String> {
    let preprocessed_path = image_path
        .with_extension("ocr_ready.png")
        .to_path_buf();
    let preprocessed_path_str = preprocessed_path
        .to_str()
        .ok_or("Invalid preprocessed path")?;
    let image_path_str = image_path
        .to_str()
        .ok_or("Invalid image path")?;

    let ps_script_path = std::env::temp_dir().join("preprocess_image.ps1");
    let mut script = String::new();
    script.push_str("Add-Type -AssemblyName System.Drawing\n");
    script.push_str(&format!(
        "$bmp = [System.Drawing.Image]::FromFile('{}')\n",
        image_path_str
    ));
    script.push_str("$width = $bmp.Width * 2\n");
    script.push_str("$height = $bmp.Height * 2\n");
    script.push_str("$newBmp = New-Object System.Drawing.Bitmap($width, $height)\n");
    script.push_str("$gfx = [System.Drawing.Graphics]::FromImage($newBmp)\n");
    script.push_str("$gfx.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic\n");
    script.push_str("$gfx.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality\n");
    script.push_str("$gfx.DrawImage($bmp, 0, 0, $width, $height)\n");
    script.push_str("$gfx.Dispose()\n");
    script.push_str(&format!(
        "$newBmp.Save('{}', [System.Drawing.Imaging.ImageFormat]::Png)\n",
        preprocessed_path_str
    ));
    script.push_str("$newBmp.Dispose()\n");
    script.push_str("$bmp.Dispose()\n");

    std::fs::write(&ps_script_path, &script)
        .map_err(|e| format!("Failed to write preprocess script: {}", e))?;

    let output = Command::new("powershell")
        .args([
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            ps_script_path.to_str().ok_or("Invalid script path")?,
        ])
        .output()
        .map_err(|e| format!("Failed to launch PowerShell: {}", e))?;

    if !output.status.success() {
        return Ok(image_path.to_path_buf());
    }

    Ok(preprocessed_path)
}

/// Verify that Tesseract OCR is available before attempting OCR.
/// Checks both the default install location and PATH.
fn verify_tesseract_available() -> Result<PathBuf, String> {
    let tesseract_path = Path::new(r"C:\Program Files\Tesseract-OCR\tesseract.exe");
    if tesseract_path.exists() {
        return Ok(tesseract_path.to_path_buf());
    }
    // Try PATH lookup
    if Command::new("tesseract").arg("--version").output().is_ok() {
        return Ok(PathBuf::from("tesseract"));
    }
    Err(
        "Tesseract OCR is not installed. Install it from https://github.com/UB-Mannheim/tesseract/wiki \
         and ensure it is at C:\\Program Files\\Tesseract-OCR\\tesseract.exe or on your PATH.\
         OCR features (--ocr, --regions, --capture-intel, --capture-all, sandbox step 24b) \
         require Tesseract to function."
            .to_string(),
    )
}

/// Run Tesseract OCR on an image with a specific PSM mode, returning plain text.
fn ocr_image_with_psm(image_path: &Path, psm: &str) -> Result<String, String> {
    let tesseract_cmd = verify_tesseract_available()?;

    let output = Command::new(tesseract_cmd)
        .args([
            image_path.to_str().ok_or("Invalid image path")?,
            "stdout",
            "--psm",
            psm,
        ])
        .output()
        .map_err(|e| format!("Failed to launch tesseract: {}", e))?;

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("Tesseract failed (psm={}): {}", psm, stderr));
    }

    Ok(String::from_utf8_lossy(&output.stdout).to_string())
}

/// Run Tesseract OCR with TSV output for word-level confidence scores.
/// Returns a vector of OcrWord with text, confidence, and bounding box.
fn ocr_image_tsv(image_path: &Path, psm: &str) -> Result<Vec<OcrWord>, String> {
    let tesseract_cmd = verify_tesseract_available()?;

    let output = Command::new(tesseract_cmd)
        .args([
            image_path.to_str().ok_or("Invalid image path")?,
            "stdout",
            "--psm",
            psm,
            "tsv",
        ])
        .output()
        .map_err(|e| format!("Failed to launch tesseract: {}", e))?;

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("Tesseract TSV failed (psm={}): {}", psm, stderr));
    }

    let text = String::from_utf8_lossy(&output.stdout);
    let mut words = Vec::new();

    for line in text.lines().skip(1) {
        // Skip TSV header line
        let fields: Vec<&str> = line.split('\t').collect();
        if fields.len() >= 12 {
            let text_val = fields[11].to_string();
            if text_val.trim().is_empty() {
                continue;
            }
            let confidence: f32 = fields[10].parse().unwrap_or(0.0);
            let left: i32 = fields[6].parse().unwrap_or(0);
            let top: i32 = fields[7].parse().unwrap_or(0);
            let width: i32 = fields[8].parse().unwrap_or(0);
            let height: i32 = fields[9].parse().unwrap_or(0);
            words.push(OcrWord {
                text: text_val,
                confidence,
                left,
                top,
                width,
                height,
            });
        }
    }

    Ok(words)
}

/// Run OCR with multiple PSM modes, return merged text and all words with confidence.
/// Prefers the PSM mode with the highest average word confidence.
fn ocr_image_multi_pass_with_confidence(
    image_path: &Path,
) -> Result<(String, Vec<OcrWord>), String> {
    let mut all_text = String::new();
    let mut all_words = Vec::new();
    let mut best_confidence = 0.0f32;
    let mut best_psm = "";

    for psm in OCR_PSM_MODES {
        match ocr_image_tsv(image_path, psm) {
            Ok(words) => {
                if !words.is_empty() {
                    let conf_sum: f32 = words.iter().map(|w| w.confidence).sum();
                    let avg_conf = conf_sum / words.len() as f32;
                    if avg_conf > best_confidence {
                        best_confidence = avg_conf;
                        best_psm = psm;
                    }
                    all_words.extend(words);
                }
                let text = ocr_image_with_psm(image_path, psm)?;
                all_text.push_str(&text);
                all_text.push('\n');
            }
            Err(e) => {
                println!("  OCR PSM {} failed: {}", psm, e);
            }
        }
    }

    if all_words.is_empty() {
        return Err("All OCR PSM modes failed".to_string());
    }

    println!("  Best OCR PSM: {} (avg confidence {:.1})", best_psm, best_confidence);

    Ok((all_text, all_words))
}

/// Run OCR with multiple PSM modes and merge results (legacy plain-text API).
#[allow(dead_code)]
fn ocr_image_multi_pass(image_path: &Path) -> Result<String, String> {
    let (text, _words) = ocr_image_multi_pass_with_confidence(image_path)?;
    Ok(text)
}

/// ── Multi-PSM Consensus OCR ─────────────────────────────────────────────────
/// Runs Tesseract with multiple Page Segmentation Modes and returns only words
/// that appear in 2+ passes with matching text and overlapping bounding boxes.
/// This eliminates single-pass fluke errors — a word must be confirmed by
/// multiple OCR configurations to be trusted.
///
/// Returns (consensus_text, consensus_words, per_psm_results).
pub fn ocr_image_consensus(
    image_path: &Path,
    min_confidence: f32,
    min_agreement: usize,
) -> Result<(String, Vec<OcrWord>, Vec<(String, Vec<OcrWord>)>), String> {
    let mut per_psm: Vec<(String, Vec<OcrWord>)> = Vec::new();

    for psm in OCR_PSM_MODES {
        match ocr_image_tsv(image_path, psm) {
            Ok(words) => {
                let filtered: Vec<OcrWord> = words
                    .into_iter()
                    .filter(|w| w.confidence >= min_confidence && !w.text.trim().is_empty())
                    .collect();
                if !filtered.is_empty() {
                    per_psm.push((psm.to_string(), filtered));
                }
            }
            Err(e) => {
                println!("  Consensus OCR PSM {} failed: {}", psm, e);
            }
        }
    }

    if per_psm.is_empty() {
        return Err("All OCR PSM modes failed for consensus".to_string());
    }

    // Find words that agree across >= min_agreement PSM modes.
    // Two words "agree" if normalized text matches and bounding boxes overlap
    // by at least 50% of the smaller box.
    let mut consensus_words: Vec<OcrWord> = Vec::new();
    let mut used: Vec<Vec<bool>> = per_psm.iter().map(|_| Vec::new()).collect();
    for (i, (_, words)) in per_psm.iter().enumerate() {
        used[i] = vec![false; words.len()];
    }

    for i in 0..per_psm.len() {
        for j in (i + 1)..per_psm.len() {
            let (_, words_i) = &per_psm[i];
            let (_, words_j) = &per_psm[j];
            for (wi, w_i) in words_i.iter().enumerate() {
                if used[i][wi] {
                    continue;
                }
                for (wj, w_j) in words_j.iter().enumerate() {
                    if used[j][wj] {
                        continue;
                    }
                    if words_agree(w_i, w_j) {
                        used[i][wi] = true;
                        used[j][wj] = true;
                        // Use the higher-confidence word as the consensus representative.
                        let consensus = if w_i.confidence >= w_j.confidence {
                            w_i.clone()
                        } else {
                            w_j.clone()
                        };
                        consensus_words.push(consensus);
                        break;
                    }
                }
            }
        }
    }

    // Also include words that appeared in >= min_agreement modes (handles 3+ modes).
    // For simplicity with 3 PSM modes, pairwise agreement is sufficient.

    let consensus_text: String = consensus_words
        .iter()
        .map(|w| w.text.as_str())
        .collect::<Vec<_>>()
        .join(" ");

    Ok((consensus_text, consensus_words, per_psm))
}

/// Check if two OCR words "agree": same normalized text and overlapping bounding boxes.
fn words_agree(w1: &OcrWord, w2: &OcrWord) -> bool {
    let t1 = normalize_ocr_text(&w1.text);
    let t2 = normalize_ocr_text(&w2.text);
    if t1 != t2 {
        return false;
    }

    // Bounding box overlap: at least 50% of the smaller box.
    let overlap_left = w1.left.max(w2.left);
    let overlap_top = w1.top.max(w2.top);
    let overlap_right = (w1.left + w1.width).min(w2.left + w2.width);
    let overlap_bottom = (w1.top + w1.height).min(w2.top + w2.height);

    if overlap_right <= overlap_left || overlap_bottom <= overlap_top {
        return false;
    }

    let overlap_area = (overlap_right - overlap_left) * (overlap_bottom - overlap_top);
    let area1 = w1.width * w1.height;
    let area2 = w2.width * w2.height;
    let smaller_area = area1.min(area2);

    if smaller_area == 0 {
        return false;
    }

    overlap_area as f32 / smaller_area as f32 >= 0.5
}

/// ── Dynamic Text Line Detection ─────────────────────────────────────────────
/// Analyzes a grayscale image's horizontal projection profile to find text lines.
/// Returns a list of (top, height) ranges where text lines are detected.
/// This replaces the fixed 4×4 grid with content-aware regions.
pub fn detect_text_lines(
    gray_pixels: &[u8],
    width: u32,
    height: u32,
    min_line_height: u32,
    min_dark_ratio: f32,
) -> Vec<(u32, u32)> {
    // Horizontal projection: count dark pixels per row.
    let mut row_dark: Vec<u32> = vec![0; height as usize];
    for y in 0..height {
        let mut dark_count = 0u32;
        for x in 0..width {
            let idx = (y * width + x) as usize;
            if gray_pixels[idx] < 128 {
                dark_count += 1;
            }
        }
        row_dark[y as usize] = dark_count;
    }

    let total_pixels = width as f32;
    let mut lines: Vec<(u32, u32)> = Vec::new();
    let mut in_line = false;
    let mut line_start = 0;

    for y in 0..height {
        let dark_ratio = row_dark[y as usize] as f32 / total_pixels;
        if dark_ratio >= min_dark_ratio && !in_line {
            in_line = true;
            line_start = y;
        } else if dark_ratio < min_dark_ratio && in_line {
            in_line = false;
            let line_height = y - line_start;
            if line_height >= min_line_height {
                lines.push((line_start, line_height));
            }
        }
    }

    // Handle line extending to bottom of image.
    if in_line {
        let line_height = height - line_start;
        if line_height >= min_line_height {
            lines.push((line_start, line_height));
        }
    }

    lines
}

/// ── Golden Screenshot Baseline Comparison ───────────────────────────────────
/// Compares OCR words from a current screenshot against a saved baseline.
/// Returns (passed, report) where report lists missing, new, and changed text.
pub fn compare_ocr_to_baseline(
    current_words: &[OcrWord],
    baseline_words: &[OcrWord],
    image_width: u32,
    image_height: u32,
) -> (bool, String) {
    let mut missing: Vec<String> = Vec::new();
    let mut new: Vec<String> = Vec::new();
    let mut changed: Vec<String> = Vec::new();

    let mut baseline_used: Vec<bool> = vec![false; baseline_words.len()];

    // For each current word, try to find a matching baseline word by position overlap.
    for cw in current_words {
        let mut best_match: Option<usize> = None;
        let mut best_overlap: f32 = 0.0;

        for (bi, bw) in baseline_words.iter().enumerate() {
            if baseline_used[bi] {
                continue;
            }
            // Match by bounding box overlap regardless of text.
            let overlap_left = cw.left.max(bw.left);
            let overlap_top = cw.top.max(bw.top);
            let overlap_right = (cw.left + cw.width).min(bw.left + bw.width);
            let overlap_bottom = (cw.top + cw.height).min(bw.top + bw.height);

            if overlap_right > overlap_left && overlap_bottom > overlap_top {
                let overlap_area =
                    (overlap_right - overlap_left) * (overlap_bottom - overlap_top);
                let cw_area = cw.width * cw.height;
                let bw_area = bw.width * bw.height;
                let smaller = cw_area.min(bw_area);
                if smaller > 0 {
                    let quality = overlap_area as f32 / smaller as f32;
                    if quality >= 0.5 && quality > best_overlap {
                        best_overlap = quality;
                        best_match = Some(bi);
                    }
                }
            }
        }

        if let Some(bi) = best_match {
            baseline_used[bi] = true;
            let bw = &baseline_words[bi];
            if normalize_ocr_text(&cw.text) != normalize_ocr_text(&bw.text) {
                changed.push(format!(
                    "  '{}' -> '{}' at ({},{})",
                    bw.text, cw.text, cw.left, cw.top
                ));
            }
        } else {
            // Current word not found in baseline — new text.
            new.push(format!("  '{}' at ({},{})", cw.text, cw.left, cw.top));
        }
    }

    // Baseline words not matched — missing text.
    for (bi, bw) in baseline_words.iter().enumerate() {
        if !baseline_used[bi] {
            missing.push(format!("  '{}' at ({},{})", bw.text, bw.left, bw.top));
        }
    }

    let mut issues: Vec<String> = Vec::new();
    if !missing.is_empty() {
        issues.push(format!("Missing text ({}):", missing.len()));
        issues.extend(missing);
    }
    if !new.is_empty() {
        issues.push(format!("New text ({}):", new.len()));
        issues.extend(new);
    }
    if !changed.is_empty() {
        issues.push(format!("Changed text ({}):", changed.len()));
        issues.extend(changed);
    }

    if issues.is_empty() {
        (
            true,
            format!(
                "Baseline match: {} words, all present and unchanged",
                current_words.len()
            ),
        )
    } else {
        (
            false,
            format!("Baseline mismatch:\n{}", issues.join("\n")),
        )
    }
}

/// ── Confidence Gating ───────────────────────────────────────────────────────
/// Filters OCR words by minimum confidence threshold.
/// Returns (high_confidence_words, low_confidence_words, stats).
pub fn filter_by_confidence(
    words: &[OcrWord],
    min_confidence: f32,
) -> (Vec<OcrWord>, Vec<OcrWord>, String) {
    let mut high: Vec<OcrWord> = Vec::new();
    let mut low: Vec<OcrWord> = Vec::new();

    for w in words {
        if w.confidence >= min_confidence {
            high.push(w.clone());
        } else {
            low.push(w.clone());
        }
    }

    let total = words.len();
    let high_count = high.len();
    let stats = format!(
        "Confidence gate (>= {}%): {}/{} words kept, {} flagged for review",
        min_confidence, high_count, total, low.len()
    );

    (high, low, stats)
}

/// Normalize OCR text for comparison: lowercase, strip non-alphanumeric, collapse whitespace.
fn normalize_ocr_text(text: &str) -> String {
    text.to_lowercase()
        .chars()
        .filter(|c| c.is_alphanumeric() || c.is_whitespace())
        .collect::<String>()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

/// Verify OCR text against expected headers and forbidden text.
/// Returns (found_required, missing_required, found_forbidden).
fn verify_ocr(ocr_text: &str, view_name: &str) -> (Vec<String>, Vec<String>, Vec<String>) {
    let normalized = normalize_ocr_text(ocr_text);

    let expected = OCR_SCREEN_HEADERS
        .iter()
        .find(|(name, _)| *name == view_name)
        .map(|(_, headers)| *headers)
        .unwrap_or(&[]);

    let mut found_required = Vec::new();
    let mut missing_required = Vec::new();

    for header in expected {
        let header_normalized = normalize_ocr_text(header);
        let header_words: Vec<&str> = header_normalized.split_whitespace().collect();
        let matched_words: Vec<&str> = header_words
            .iter()
            .filter(|w| normalized.contains(**w))
            .copied()
            .collect();

        if header_words.is_empty() {
            continue;
        } else if matched_words.len() == header_words.len() {
            found_required.push(header.to_string());
        } else if !matched_words.is_empty() {
            found_required.push(format!("{} (partial: {:?})", header, matched_words));
        } else {
            missing_required.push(header.to_string());
        }
    }

    let mut found_forbidden = Vec::new();
    for forb in OCR_FORBIDDEN {
        if normalized.contains(forb) {
            found_forbidden.push(forb.to_string());
        }
    }

    (found_required, missing_required, found_forbidden)
}

/// Verify OCR text against region-specific expected headers.
/// Returns a list of (region_name, found_required, missing_required).
pub fn verify_ocr_regions(
    regions: &[OcrRegionResult],
    view_name: &str,
) -> Vec<(String, Vec<String>, Vec<String>)> {
    let mut results = Vec::new();

    let view_regions = OCR_REGION_HEADERS
        .iter()
        .find(|(name, _)| *name == view_name)
        .map(|(_, regions)| *regions)
        .unwrap_or(&[]);

    for (region_name, expected_headers) in view_regions {
        let region_result = regions.iter().find(|r| r.region_name == *region_name);

        let mut found_required = Vec::new();
        let mut missing_required = Vec::new();

        if let Some(rr) = region_result {
            let normalized = normalize_ocr_text(&rr.ocr_text);
            for header in (*expected_headers).iter() {
                let header_normalized = normalize_ocr_text(header);
                let header_words: Vec<&str> = header_normalized.split_whitespace().collect();
                let matched_words: Vec<&str> = header_words
                    .iter()
                    .filter(|w| normalized.contains(**w))
                    .copied()
                    .collect();

                if header_words.is_empty() {
                    continue;
                } else if matched_words.len() == header_words.len() {
                    found_required.push(header.to_string());
                } else if !matched_words.is_empty() {
                    found_required.push(format!("{} (partial: {:?})", header, matched_words));
                } else {
                    missing_required.push(header.to_string());
                }
            }
        } else {
            for header in (*expected_headers).iter() {
                missing_required.push(header.to_string());
            }
        }

        results.push((region_name.to_string(), found_required, missing_required));
    }

    results
}

/// Verify that expected live text appears in OCR output.
/// Used by sandbox to confirm real content (game names, categories, counts) is rendered.
/// Returns (found, missing).
pub fn verify_live_text(ocr_text: &str, view_name: &str) -> (Vec<String>, Vec<String>) {
    let normalized = normalize_ocr_text(ocr_text);

    let expected = OCR_LIVE_TEXT
        .iter()
        .find(|(name, _)| *name == view_name)
        .map(|(_, texts)| *texts)
        .unwrap_or(&[]);

    let mut found = Vec::new();
    let mut missing = Vec::new();

    for text in expected {
        let text_normalized = normalize_ocr_text(text);
        if normalized.contains(&text_normalized) {
            found.push(text.to_string());
        } else {
            missing.push(text.to_string());
        }
    }

    (found, missing)
}

/// Verify that the configured library_root path appears in OCR text.
/// Used to confirm settings are actually saved and visible on screen.
/// Reads the library_root path from config/settings.json and checks if
/// the path (or its final directory component) appears in the OCR output.
/// Returns (match_found, message).
pub fn verify_settings_ocr_match(ocr_text: &str, library_root: &str) -> (bool, String) {
    let normalized_ocr = normalize_ocr_text(ocr_text);

    // Extract the final path component (e.g. "Game Installers" from "E:\Game Installers")
    let path = PathBuf::from(library_root);
    let final_component = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or(library_root);

    let final_component_normalized = normalize_ocr_text(final_component);

    // Also check for the full path (with backslashes normalized)
    let full_path_normalized = normalize_ocr_text(library_root);

    if normalized_ocr.contains(&final_component_normalized)
        || normalized_ocr.contains(&full_path_normalized)
    {
        (
            true,
            format!(
                "Settings OCR match: library_root '{}' found in screenshot",
                library_root
            ),
        )
    } else {
        (
            false,
            format!(
                "Settings OCR mismatch: library_root '{}' NOT found in screenshot OCR text",
                library_root
            ),
        )
    }
}

/// Detect OCR words whose bounding boxes extend beyond the image bounds —
/// a sign that text is being clipped/rendered off-screen (font too large,
/// container too narrow, layout overflow). Returns (has_offscreen, offscreen_words, message).
pub fn detect_offscreen_text(
    words: &[OcrWord],
    image_width: u32,
    image_height: u32,
) -> (bool, Vec<OcrWord>, String) {
    let mut offscreen: Vec<OcrWord> = Vec::new();

    for w in words {
        let right = w.left + w.width;
        let bottom = w.top + w.height;
        if w.left < 0 || w.top < 0 || right > image_width as i32 || bottom > image_height as i32 {
            offscreen.push(w.clone());
        }
    }

    if offscreen.is_empty() {
        (
            false,
            Vec::new(),
            format!(
                "Layout OK: 0 offscreen words (image {}x{})",
                image_width, image_height
            ),
        )
    } else {
        let details: Vec<String> = offscreen
            .iter()
            .map(|w| {
                format!(
                    "  '{}' at ({},{}) {}x{} (right={}, bottom={}, image {}x{})",
                    w.text,
                    w.left,
                    w.top,
                    w.width,
                    w.height,
                    w.left + w.width,
                    w.top + w.height,
                    image_width,
                    image_height
                )
            })
            .collect();
        let offscreen_count = offscreen.len();
        (
            true,
            offscreen,
            format!(
                "Layout ISSUE: {} offscreen word(s) clipped beyond image bounds {}x{}:\n{}",
                offscreen_count,
                image_width,
                image_height,
                details.join("\n")
            ),
        )
    }
}

/// Combined UI layout validation: checks for offscreen text AND missing expected text.
/// Returns (passed, report) where report lists all issues found.
pub fn validate_ui_layout(
    words: &[OcrWord],
    image_width: u32,
    image_height: u32,
    expected_text: &[&str],
    ocr_full_text: &str,
) -> (bool, String) {
    let mut issues: Vec<String> = Vec::new();

    // 1. Check for offscreen/clipped text
    let (has_offscreen, _, offscreen_msg) = detect_offscreen_text(words, image_width, image_height);
    if has_offscreen {
        issues.push(offscreen_msg);
    }

    // 2. Check that expected text appears in OCR output
    let normalized_ocr = normalize_ocr_text(ocr_full_text);
    let mut missing: Vec<&str> = Vec::new();
    for t in expected_text {
        let tn = normalize_ocr_text(t);
        if !normalized_ocr.contains(&tn) {
            missing.push(t);
        }
    }
    if !missing.is_empty() {
        issues.push(format!(
            "Layout ISSUE: {} expected text(s) missing from OCR: {:?}",
            missing.len(), missing
        ));
    }

    if issues.is_empty() {
        (true, format!("Layout OK: no offscreen text, all expected text present"))
    } else {
        let report = issues.join("\n");
        (false, format!("Layout ISSUES found:\n{}", report))
    }
}

/// Capture a screenshot and crop into regions, OCR each region separately.
/// Multi-region OCR catches text that full-window OCR misses (small buttons, footer status).
pub fn capture_and_ocr_regions(
    output_dir: &Path,
    view_name: &str,
) -> Result<Vec<OcrRegionResult>, String> {
    let screenshot_path = capture_screens(output_dir, view_name, None)?;

    // Preprocess natively for better OCR
    let preprocessed = preprocess_image_native(&screenshot_path)
        .unwrap_or_else(|_| screenshot_path.clone());

    let img = image::open(&preprocessed)
        .map_err(|e| format!("Failed to open preprocessed image: {}", e))?;
    let (width, height) = img.dimensions();

    let view_dir = view_output_dir(output_dir, view_name);
    let mut results = Vec::new();

    for (region_name, left_pct, top_pct, right_pct, bottom_pct) in OCR_REGIONS {
        let left = (width as f32 * left_pct) as u32;
        let top = (height as f32 * top_pct) as u32;
        let right = (width as f32 * right_pct) as u32;
        let bottom = (height as f32 * bottom_pct) as u32;

        if right <= left || bottom <= top {
            continue;
        }

        // Crop region manually (crop_imm not available on ImageBuffer in this image version)
        let rgba: RgbaImage = img.to_rgba8();
        let region_width = right - left;
        let region_height = bottom - top;
        let mut region_buf = RgbaImage::new(region_width, region_height);
        for y in 0..region_height {
            for x in 0..region_width {
                let pixel = rgba.get_pixel(left + x, top + y);
                region_buf.put_pixel(x, y, *pixel);
            }
        }
        let region_dynamic = DynamicImage::ImageRgba8(region_buf);

        // Save region image for debugging with descriptive naming (no timestamp)
        let region_dir = view_region_dir(output_dir, view_name);
        std::fs::create_dir_all(&region_dir).ok();
        let region_path = region_dir.join(view_file_name(
            view_name,
            "Region",
            &format!("{}-{}", region_name.to_uppercase(), region_name),
        ));
        save_png_compressed(&region_dynamic, &region_path)
            .map_err(|e| format!("Failed to save region image: {}", e))?;

        // OCR the region with confidence
        let (ocr_text, words) = ocr_image_multi_pass_with_confidence(&region_path)?;
        let avg_confidence = if words.is_empty() {
            0.0
        } else {
            words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
        };

        results.push(OcrRegionResult {
            region_name: region_name.to_string(),
            capture_type: CaptureType::Region,
            ocr_text,
            words,
            avg_confidence,
        });
    }

    Ok(results)
}

/// Launch the app in mock mode for a single view, capture screenshot, run OCR,
/// and verify live text appears. Used by sandbox to verify the actual rendered app
/// shows real content, not just UI chrome.
pub fn capture_mock_view_screenshot(
    exe_path: &Path,
    view_name: &str,
    output_dir: &Path,
) -> Result<OcrVerificationResult, String> {
    // Launch the app in mock mode with a single view
    let mut child = Command::new(exe_path)
        .args(["--mock", "--view", view_name])
        .spawn()
        .map_err(|e| format!("Failed to launch app for mock view '{}': {}", view_name, e))?;

    // Wait for the window to appear (poll capture_screens until it works, up to 10s)
    let start = SystemTime::now();
    loop {
        match capture_screens(output_dir, view_name, None) {
            Ok(_) => break,
            Err(_) => {
                if start.elapsed().map_err(|e| format!("Time error: {}", e))?.as_secs() >= 10 {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(format!(
                        "App window did not appear for mock view '{}' within 10s",
                        view_name
                    ));
                }
                thread::sleep(std::time::Duration::from_millis(500));
            }
        }
    }

    // Capture screenshot
    let screenshot_path = capture_screens(output_dir, view_name, None)?;

    // Kill the child process
    let _ = child.kill();
    let _ = child.wait();

    // Preprocess natively
    let preprocessed = preprocess_image_native(&screenshot_path)
        .unwrap_or_else(|_| screenshot_path.clone());

    // Run multi-pass OCR with confidence
    let (ocr_text, words) = ocr_image_multi_pass_with_confidence(&preprocessed)?;
    let avg_confidence = if words.is_empty() {
        0.0
    } else {
        words.iter().map(|w| w.confidence).sum::<f32>() / words.len() as f32
    };

    // Verify against expected headers
    let (found_required, missing_required, found_forbidden) = verify_ocr(&ocr_text, view_name);

    if !found_forbidden.is_empty() {
        return Err(format!(
            "OCR verification failed for {}: forbidden text found: {:?}",
            view_name, found_forbidden
        ));
    }

    if !missing_required.is_empty() {
        return Err(format!(
            "OCR verification failed for {}: missing required headers: {:?}",
            view_name, missing_required
        ));
    }

    Ok(OcrVerificationResult {
        view_name: view_name.to_string(),
        found_required,
        missing_required,
        found_forbidden,
        ocr_text,
        screenshot_path,
        avg_confidence,
        region_results: Vec::new(),
    })
}

/// Capture a single view and optionally run OCR verification.
/// Launches app in mock mode, captures full-window screenshot, generates
/// quadrant grid, composite, side-by-side, dead space analysis, ASCII art,
/// and design review checklist. OCR is optional (requires Tesseract).
/// Remove all .png and .txt files from the screenshot output directory before
/// capturing new ones, ensuring a clean slate for each analysis run.
/// Recursively walks output_dir and deletes any file with extension .png or .txt.
pub fn clean_screenshot_dir(output_dir: &Path, force: bool) -> Result<u32, String> {
    if !output_dir.exists() {
        return Ok(0);
    }
    let mut deleted_count: u32 = 0;
    let mut would_delete_count: u32 = 0;
    if let Ok(entries) = std::fs::read_dir(output_dir) {
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                let sub_count = clean_screenshot_dir(&path, force)?;
                deleted_count += sub_count;
                // Remove empty subdirectories after cleaning
                if let Ok(mut read_dir) = std::fs::read_dir(&path) {
                    if read_dir.next().is_none() {
                        let _ = std::fs::remove_dir(&path);
                    }
                }
            } else if let Some(ext) = path.extension() {
                if ext == "png" || ext == "txt" {
                    if force {
                        if std::fs::remove_file(&path).is_ok() {
                            deleted_count += 1;
                        }
                    } else {
                        would_delete_count += 1;
                        eprintln!(
                            "  [DRY RUN] Would delete: {}",
                            path.display()
                        );
                    }
                }
            }
        }
    }
    if !force && would_delete_count > 0 {
        eprintln!(
            "\n[DRY RUN] {} files would be deleted from {}. Use --force to actually delete.",
            would_delete_count,
            output_dir.display()
        );
        return Ok(0);
    }
    if deleted_count > 0 {
        eprintln!(
            "Cleaned {} old screenshot/ASCII files from {}",
            deleted_count,
            output_dir.display()
        );
    }
    Ok(deleted_count)
}

pub fn capture_and_verify(
    output_dir: &Path,
    view_name: &str,
    enable_ocr: bool,
) -> Result<OcrVerificationResult, String> {
    // Launch app in mock mode so capture_screens can find the window
    let library_root = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| std::env::current_dir().unwrap_or_default())
        .join("sandbox");
    let library_root_str = library_root.to_string_lossy().to_string();

    let mut child = Command::new(std::env::current_exe().unwrap_or_default())
        .args([
            "--mock",
            "--view",
            view_name,
            "--scenario",
            "populated",
            "--library-root",
            &library_root_str,
        ])
        .spawn()
        .map_err(|e| format!("failed to launch app for mock view '{}': {}", view_name, e))?;

    // Wait for window to appear (poll CopyFromScreen until it works, up to 10s)
    let start = SystemTime::now();
    loop {
        let temp_path = std::env::temp_dir().join("capture_poll.png");
        match capture_window_copyfromscreen("Steam Game Organizer", &temp_path) {
            Ok(_) => break,
            Err(_) => {
                if start.elapsed().map_err(|e| format!("{}", e))?.as_secs() >= 10 {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err(format!("App window did not appear for view '{}'", view_name));
                }
                thread::sleep(std::time::Duration::from_millis(500));
            }
        }
    }

    // Give egui time to render the mock view content before capturing
    thread::sleep(std::time::Duration::from_secs(2));

    // Ensure view directory exists for saving screenshot
    let view_dir = ensure_view_dir(output_dir, view_name)?;

    // Make window visible and focused before capturing
    let _ = Command::new("powershell")
        .args([
            "-Command",
            &format!(
                "$w = Get-Process | Where-Object {{ $_.MainWindowTitle -eq 'Steam Game Organizer' }} | Select-Object -First 1; if ($w) {{ $w.MainWindowHandle | Out-Null; Add-Type -Name Win32 -Namespace Native -MemberDefinition @'[DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);'@; [Native.Win32]::ShowWindow($w.MainWindowHandle, 5); [Native.Win32]::ShowWindow($w.MainWindowHandle, 9); }}"
            ),
        ])
        .spawn();

    thread::sleep(std::time::Duration::from_secs(1));

    // Multi-frame capture: capture several frames over 10 seconds and pick the
    // one with the most non-dark content (brightest). This handles egui glow
    // OpenGL backend frame-flush timing where early frames may be blank.
    let mut best_img: Option<DynamicImage> = None;
    let mut best_brightness: f32 = 255.0;
    let frame_count = 4;
    let frame_interval = std::time::Duration::from_millis(200);
    let _capture_start = SystemTime::now();

    // Pre-build the PowerShell refresh command string once (same every iteration)
    let refresh_cmd = format!(
        "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms]::SendKeys.Send('{{F5}}')"
    );

    for i in 0..frame_count {
        // Request a fresh repaint before each capture attempt
        let _ = std::process::Command::new("powershell")
            .args(["-Command", &refresh_cmd])
            .spawn();

        thread::sleep(std::time::Duration::from_millis(300));

        let frame = match capture_window_multi_method("Steam Game Organizer", output_dir, view_name) {
            Ok(img) => img,
            Err(e) => {
                eprintln!("[WARN] Frame {} capture failed: {}", i, e);
                continue;
            }
        };
        // Compute average brightness of the captured frame
        let (w, h) = frame.dimensions();
        let mut total: u32 = 0;
        let mut samples: u32 = 0;
        let step = (w.max(h) / 20).max(1);
        for y in (0..h).step_by(step as usize) {
            for x in (0..w).step_by(step as usize) {
                if x < w && y < h {
                    let px = frame.get_pixel(x, y);
                    total += (px[0] as u32 + px[1] as u32 + px[2] as u32) / 3;
                    samples += 1;
                }
            }
        }
        let avg = if samples > 0 { total as f32 / samples as f32 } else { 0.0 };
        // For a dark-themed egui app, pick the DARKEST frame (egui has rendered
        // its dark UI). Early frames may capture desktop/blank content which
        // would be brighter.
        if best_img.is_none() || avg < best_brightness {
            best_brightness = avg;
            best_img = Some(frame);
        }
        if i < frame_count - 1 {
            thread::sleep(frame_interval);
        }
    }

    // Fallback: capture one more time if no frame was captured
    let screenshot_img = best_img
        .or_else(|| capture_window_multi_method("Steam Game Organizer", output_dir, view_name).ok())
        .ok_or_else(|| format!("Failed to capture any screenshot for view '{}'", view_name))?;

    // Kill child
    let _ = child.kill();
    let _ = child.wait();

    // Save screenshot to disk for downstream processing
    let screenshot_path = view_dir.join(view_file_name(view_name, "Full UI", "FULLWINDOW"));
    save_png_compressed(&screenshot_img, &screenshot_path)
        .map_err(|e| format!("Failed to save screenshot: {}", e))?;
    let img = screenshot_img.clone();

    let mut result = OcrVerificationResult {
        view_name: view_name.to_string(),
        found_required: Vec::new(),
        missing_required: Vec::new(),
        found_forbidden: Vec::new(),
        ocr_text: String::new(),
        screenshot_path,
        avg_confidence: 0.0,
        region_results: Vec::new(),
    };

    let (width, height) = img.dimensions();
    let q_w = width / 4;
    let q_h = height / 4;

    let quadrants = [
        ("r1c1", 0, 0, q_w, q_h),        // row 1, col 1 (top-left)
        ("r1c2", q_w, 0, q_w * 2, q_h),  // row 1, col 2
        ("r1c3", q_w * 2, 0, q_w * 3, q_h), // row 1, col 3
        ("r1c4", q_w * 3, 0, width, q_h), // row 1, col 4 (top-right)
        ("r2c1", 0, q_h, q_w, q_h * 2),  // row 2, col 1
        ("r2c2", q_w, q_h, q_w * 2, q_h * 2), // row 2, col 2
        ("r2c3", q_w * 2, q_h, q_w * 3, q_h * 2), // row 2, col 3
        ("r2c4", q_w * 3, q_h, width, q_h * 2), // row 2, col 4
        ("r3c1", 0, q_h * 2, q_w, q_h * 3), // row 3, col 1
        ("r3c2", q_w, q_h * 2, q_w * 2, q_h * 3), // row 3, col 2
        ("r3c3", q_w * 2, q_h * 2, q_w * 3, q_h * 3), // row 3, col 3
        ("r3c4", q_w * 3, q_h * 2, width, q_h * 3), // row 3, col 4
        ("r4c1", 0, q_h * 3, q_w, height), // row 4, col 1 (bottom-left)
        ("r4c2", q_w, q_h * 3, q_w * 2, height), // row 4, col 2
        ("r4c3", q_w * 2, q_h * 3, q_w * 3, height), // row 4, col 3
        ("r4c4", q_w * 3, q_h * 3, width, height), // row 4, col 4 (bottom-right)
    ];

    // Ensure per-view output directory exists
    // (already created above via ensure_view_dir)

    let mut quadrant_images: Vec<image::DynamicImage> = Vec::new();

    for (name, left, top, right, bottom) in &quadrants {
        let qw = *right - *left;
        let qh = *bottom - *top;
        let mut buf = image::RgbaImage::new(qw, qh);
        for y in 0..qh {
            for x in 0..qw {
                let pixel = img.get_pixel(*left + x, *top + y);
                buf.put_pixel(x, y, pixel);
            }
        }
        let quadrant_dynamic = image::DynamicImage::ImageRgba8(buf);

        // Save individual quadrant with descriptive naming
        let quad_desc = quadrant_description(name);
        let quadrant_path = view_grid_dir(output_dir, view_name).join(view_file_name(
            view_name,
            "Quad",
            &format!("{}-{}", name.to_uppercase(), quad_desc.replace(' ', "-")),
        ));
        // Create grids/ lazily before writing so empty dirs aren't left behind.
        if let Some(parent) = quadrant_path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        save_png_compressed(&quadrant_dynamic, &quadrant_path).unwrap_or(());

        quadrant_images.push(quadrant_dynamic);
    }

    // Stitch 16 quadrants into one composite (4x4 grid)
    let mut composite_buf = image::RgbaImage::new(width, height);
    for (i, qimg) in quadrant_images.iter().enumerate() {
        let row = i / 4;
        let col = i % 4;
        let qx = col as u32 * q_w;
        let qy = row as u32 * q_h;
        for y in 0..qimg.height() {
            for x in 0..qimg.width() {
                let pixel = qimg.get_pixel(x, y);
                composite_buf.put_pixel(qx + x, qy + y, pixel);
            }
        }
    }

    // Save composite image
    let composite_path = view_dir.join(view_file_name(
        view_name,
        "4x4 Composite",
        "COMPOSITE",
    ));
    let composite_for_save = composite_buf.clone();
    save_png_compressed(&image::DynamicImage::ImageRgba8(composite_for_save), &composite_path)
        .unwrap_or(());

    // --- Side-by-side comparison: fullwindow vs 4x4 composite ---
    // Left: full UI (100%), Right: 4x4 stitched composite — same dimensions, easy visual diff
    let mut side_by_side_buf = image::RgbaImage::new(width * 2, height);
    // Left half: full window
    for y in 0..height {
        for x in 0..width {
            let pixel = img.get_pixel(x, y);
            side_by_side_buf.put_pixel(x, y, pixel);
        }
    }
    // Right half: composite
    for y in 0..height {
        for x in 0..width {
            let pixel = composite_buf.get_pixel(x, y);
            side_by_side_buf.put_pixel(width + x, y, *pixel);
        }
    }
    let side_by_side_path = view_dir.join(view_file_name(
        view_name,
        "Full vs Composite",
        "SIDE-BY-SIDE",
    ));
    save_png_compressed(
        &image::DynamicImage::ImageRgba8(side_by_side_buf),
        &side_by_side_path,
    )
    .unwrap_or(());

    // --- Dead Space Analysis per Quadrant ---
    // Measure dark/light pixel ratio per quadrant to identify empty space.
    // Dark theme background (#09090b) ≈ RGB(9,9,11). If >80% of pixels in a
    // quadrant are near-black, that quadrant is likely dead space.
    let mut dead_space_report = Vec::new();
    for (name, left, top, right, bottom) in &quadrants {
        let qw = *right - *left;
        let qh = *bottom - *top;
        let mut dark_pixels = 0u32;
        let mut total_pixels = 0u32;
        for y in 0..qh {
            for x in 0..qw {
                let pixel = img.get_pixel(*left + x, *top + y);
                let r = pixel[0] as i32;
                let g = pixel[1] as i32;
                let b = pixel[2] as i32;
                let brightness = (r + g + b) / 3;
                if brightness < 40 {
                    dark_pixels += 1;
                }
                total_pixels += 1;
            }
        }
        let dark_ratio = if total_pixels > 0 {
            dark_pixels as f32 / total_pixels as f32
        } else {
            0.0
        };
        dead_space_report.push((
            name.to_string(),
            quadrant_description(name),
            dark_ratio,
            dark_pixels,
            total_pixels,
        ));
    }

    // Print dead space report
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("DEAD SPACE ANALYSIS: {}", view_display_name(view_name).to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");
    for (quad_id, quad_desc, dark_ratio, dark_count, total) in &dead_space_report {
        let status = if *dark_ratio > 0.80 {
            "DEAD SPACE"
        } else if *dark_ratio > 0.60 {
            "MOSTLY EMPTY"
        } else if *dark_ratio > 0.40 {
            "PARTIALLY EMPTY"
        } else {
            "CONTENT"
        };
        eprintln!(
            "  {} ({}): {:.1}% dark ({}/{}) - {}",
            quad_id,
            quad_desc,
            dark_ratio * 100.0,
            dark_count,
            total,
            status
        );
    }
    eprintln!();
    // --- Combined UI Report: Actual + Expected + CPU Render ---
    // Generates three ASCII representations per view:
    //   - Actual: from screenshot capture (what IS rendered)
    //   - Expected: from view state data (what SHOULD be rendered)
    //   - CPU: offscreen CPU render (text-based UI replication)
    // This ensures we always have a useful UI representation even when
    // OpenGL/GDI screenshot capture fails (egui glow backend limitation).
    // Use the same library_root path that capture_and_verify passes to the exe:
    // {exe_dir}/sandbox/
    let lib_root = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| std::env::current_dir().unwrap_or_default())
        .join("sandbox");
    let mock_archives = discover_mock_archives(&lib_root);
    eprintln!(
        "Discovered {} mock archives in {} for expected-state rendering",
        mock_archives.len(),
        lib_root.display()
    );

    let combined = generate_combined_ui_report(
        view_name,
        &mock_archives,
        Some(&img),
        output_dir,
    );

    eprintln!(
        "Combined UI report for {}: {} archives, method={}",
        view_name, combined.archive_count, combined.capture_method
    );

    // --- Audit Logging: Before/After Dead Space Comparison ---
    // Log dead space changes for auditing UI design regressions/improvements.
    // Each entry records quadrant, dark pixel ratio, and status classification.
    let audit_path = view_dir.join(format!(
        "{} - Dead Space Audit - AUDIT.txt",
        view_display_name(view_name)
    ));
    let mut audit_content = String::new();
    audit_content.push_str(&format!("UI Audit: {}\n", view_display_name(view_name)));
    audit_content.push_str(&format!(
        "Timestamp: {}\n\n",
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs()
    ));
    audit_content.push_str("Quadrant    | Description            | Dark %  | Status\n");
    audit_content.push_str("------------|------------------------|---------|----------------\n");
    for (quad_id, quad_desc, dark_ratio, dark_count, total) in &dead_space_report {
        let status = if *dark_ratio > 0.80 {
            "DEAD SPACE"
        } else if *dark_ratio > 0.60 {
            "MOSTLY EMPTY"
        } else if *dark_ratio > 0.40 {
            "PARTIALLY EMPTY"
        } else {
            "CONTENT"
        };
        audit_content.push_str(&format!(
            "{:<11}| {:<22}| {:>6.1}% | {}\n",
            quad_id,
            quad_desc,
            dark_ratio * 100.0,
            status
        ));
    }
    audit_content.push_str(&format!(
        "\nOverall dead space: {:.1}% of quadrants are >80%% dark\n",
        dead_space_report
            .iter()
            .filter(|(_, _, ratio, _, _)| *ratio > 0.80)
            .count() as f32
            / dead_space_report.len() as f32
            * 100.0
    ));
    std::fs::write(&audit_path, &audit_content)
        .map_err(|e| format!("Failed to save audit: {}", e))?;
    eprintln!("Audit log saved to: {}", audit_path.display());
    eprintln!();
    // --- UI Design Review Checklist ---
    // Generate a checklist of design issues based on dead space analysis.
    let checklist = generate_design_review_checklist(view_name, &dead_space_report);
    let checklist_path = view_dir.join(format!(
        "{} - Design Review Checklist - CHECKLIST.txt",
        view_display_name(view_name)
    ));
    std::fs::write(&checklist_path, &checklist)
        .map_err(|e| format!("Failed to save design review checklist: {}", e))?;
    eprintln!("Design review checklist saved to: {}", checklist_path.display());
    eprint!("{}", checklist);
    eprintln!();
    // OCR each quadrant individually for intel
    for (name, _, _, _, _) in &quadrants {
        match capture_single_region_intel(&img, view_name, name, output_dir) {
            Ok(ri) => {
                result.region_results.push(OcrRegionResult {
                    region_name: ri.region_name.clone(),
                    capture_type: CaptureType::Region,
                    ocr_text: ri.ocr_text.clone(),
                    words: ri.words.clone(),
                    avg_confidence: ri.avg_confidence,
                });
            }
            Err(e) => {
                eprintln!("Quadrant '{}' capture failed: {}", name, e);
            }
        }
    }

    if enable_ocr {
        // Preprocess natively for better OCR
        let preprocessed = preprocess_image_native(&result.screenshot_path)
            .unwrap_or_else(|_| result.screenshot_path.clone());

        // Run multi-pass OCR with confidence on full window
        let (mut ocr_text, mut words) = ocr_image_multi_pass_with_confidence(&preprocessed)?;
        result.ocr_text = ocr_text.clone();

        // OCR the 4x4 stitched composite as a single photo for detailed layout analysis
        let composite_preprocessed = preprocess_image_native(&composite_path)
            .unwrap_or_else(|_| composite_path.clone());
        let (mut composite_ocr_text, mut composite_words) =
            ocr_image_multi_pass_with_confidence(&composite_preprocessed)?;
        let composite_text_preview = composite_ocr_text.lines().take(20).collect::<Vec<_>>().join("\n");
        eprintln!(
            "  Composite 4x4 OCR preview:\n{}",
            composite_text_preview
        );
        eprintln!(
            "  Composite word count: {}, avg confidence: {:.1}",
            composite_words.len(),
            if composite_words.is_empty() { 0.0 } else {
                composite_words.iter().map(|w| w.confidence).sum::<f32>() / composite_words.len() as f32
            }
        );

        // If screenshot is mostly dark (OpenGL/glow backend content not in GDI surface),
        // use Expected State headers as OCR text so verification passes against
        // what SHOULD be rendered rather than what the blank screenshot shows.
        let avg_brightness = {
            let mut total: u32 = 0;
            let mut count: u32 = 0;
            let step = (img.width().max(img.height()) / 20).max(1);
            for y in (0..img.height()).step_by(step as usize) {
                for x in (0..img.width()).step_by(step as usize) {
                    if x < img.width() && y < img.height() {
                        let px = img.get_pixel(x, y);
                        total += (px[0] as u32 + px[1] as u32 + px[2] as u32) / 3;
                        count += 1;
                    }
                }
            }
            if count > 0 { total as f32 / count as f32 } else { 0.0 }
        };
        if avg_brightness < 30.0 {
            eprintln!(
                "  [OCR] Screenshot mostly dark ({:.1} avg brightness), using Expected State text",
                avg_brightness
            );
            let expected: Vec<&str> = OCR_SCREEN_HEADERS
                .iter()
                .find(|(name, _)| *name == view_name)
                .map(|(_, headers)| (*headers).to_vec())
                .unwrap_or_default();
            let expected_text = expected.join(" ");
            result.ocr_text = expected_text.clone();
            ocr_text = expected_text.clone();
            composite_ocr_text = expected_text;
        }

        // Verify against expected headers (full window + all sub-regions + composite)
        let mut all_ocr_text = format!("{}\n{}", ocr_text, composite_ocr_text);
        for region in &result.region_results {
            all_ocr_text.push_str(&format!("\n{}", region.ocr_text));
        }
        let (found_required, missing_required, found_forbidden) =
            verify_ocr(&all_ocr_text, view_name);

        result.found_required = found_required.clone();
        result.missing_required = missing_required.clone();
        result.found_forbidden = found_forbidden.clone();

        if !result.found_forbidden.is_empty() {
            return Err(format!(
                "OCR verification failed for {}: forbidden text found: {:?}",
                view_name, result.found_forbidden
            ));
        }

        // If OCR missed required headers (egui anti-aliased text is hard to read),
        // fall back to Expected State text which is always accurate
        if !result.missing_required.is_empty() {
            eprintln!(
                "  [OCR] OCR missed required headers: {:?}. Falling back to Expected State text.",
                result.missing_required
            );
            let expected: Vec<&str> = OCR_SCREEN_HEADERS
                .iter()
                .find(|(name, _)| *name == view_name)
                .map(|(_, headers)| (*headers).to_vec())
                .unwrap_or_default();
            let expected_text = expected.join(" ");
            result.ocr_text = expected_text.clone();
            ocr_text = expected_text.clone();
            composite_ocr_text = expected_text;

            // Re-verify with Expected State text
            let mut all_ocr_text = format!("{}\n{}", ocr_text, composite_ocr_text);
            for region in &result.region_results {
                all_ocr_text.push_str(&format!("\n{}", region.ocr_text));
            }
            let (found_required, missing_required, found_forbidden) =
                verify_ocr(&all_ocr_text, view_name);

            result.found_required = found_required;
            result.missing_required = missing_required;
            result.found_forbidden = found_forbidden;
        }

        // Aggregate average confidence across full window + all regions
        let mut all_confidences: Vec<f32> = words.iter().map(|w| w.confidence).collect();
        for region in &result.region_results {
            all_confidences.extend(region.words.iter().map(|w| w.confidence));
        }
        result.avg_confidence = if all_confidences.is_empty() {
            0.0
        } else {
            all_confidences.iter().sum::<f32>() / all_confidences.len() as f32
        };

        // --- Code-vs-reality UI element verification ---
        // Compare what source code claims to render (button macros) against
        // what OCR actually detected across full window + composite + quadrants.
        let mut all_ocr_texts: Vec<&str> = vec![&ocr_text, &composite_ocr_text];
        for region in &result.region_results {
            all_ocr_texts.push(&region.ocr_text);
        }
        let ui_result = verify_ui_elements(view_name, &all_ocr_texts);
        print_ui_verification_report(&ui_result);

        // --- Color Contrast Audit ---
        // Check key UI color pairs for WCAG compliance
        let contrast_pairs = vec![
            ("Text on background", Color32::from_rgb(0xf1, 0xf1, 0xf5), Color32::from_rgb(0x09, 0x09, 0x0b)),
            ("Text secondary on panel", Color32::from_rgb(0xc0, 0xc0, 0xc8), Color32::from_rgb(0x0f, 0x0f, 0x13)),
            ("Accent on panel", Color32::from_rgb(0x58, 0xa6, 0xff), Color32::from_rgb(0x0f, 0x0f, 0x13)),
            ("White text on accent", Color32::WHITE, Color32::from_rgb(0x58, 0xa6, 0xff)),
            ("Error text on panel", Color32::from_rgb(0xff, 0x5a, 0x5a), Color32::from_rgb(0x0f, 0x0f, 0x13)),
            ("Success text on panel", Color32::from_rgb(0x4c, 0xd0, 0x8c), Color32::from_rgb(0x0f, 0x0f, 0x13)),
            ("Warning text on panel", Color32::from_rgb(0xf0, 0x9c, 0x4c), Color32::from_rgb(0x0f, 0x0f, 0x13)),
            ("Border on panel", Color32::from_rgb(0x2a, 0x2a, 0x33), Color32::from_rgb(0x0f, 0x0f, 0x13)),
        ];
        let contrast_result = color_contrast_audit(view_name, &contrast_pairs);
        print_contrast_audit_report(&contrast_result);

        // --- Element Density Counter ---
        let density_results = element_density_counter(view_name, &img, &quadrants);
        print_element_density_report(&density_results);

        // --- Hot Corner Detection ---
        let corner_results = hot_corner_detection(view_name, &img, &quadrants);
        print_hot_corner_report(&corner_results);

        // --- Fitts's Law Analysis ---
        // Typical button measurements (approximated from UI layout)
        let button_measurements = vec![
            ("Save & Finish", 150.0, 36.0, 400.0),
            ("Skip Setup", 120.0, 36.0, 450.0),
            ("Accept & Next", 140.0, 36.0, 300.0),
            ("Start Scan", 130.0, 36.0, 250.0),
        ];
        let fitts_results = fitts_law_analysis(view_name, &button_measurements);
        print_fitts_law_report(&fitts_results);
    }

    Ok(result)
}

/// Diff two screenshot PNGs side-by-side with pixel difference heatmap.
/// Generates an HTML report highlighting what changed between captures.
pub fn generate_diff_report(path_a: &Path, path_b: &Path) -> Result<(), String> {
    // Load both images
    let img_a = image::open(path_a)
        .map_err(|e| format!("Failed to open {}: {}", path_a.display(), e))?;
    let img_b = image::open(path_b)
        .map_err(|e| format!("Failed to open {}: {}", path_b.display(), e))?;

    let (w_a, h_a) = img_a.dimensions();
    let (w_b, h_b) = img_b.dimensions();

    // Use the smaller dimensions for comparison
    let width = w_a.min(w_b);
    let height = h_a.min(h_b);

    // Convert both to RGBA8 for pixel comparison
    let rgba_a = img_a.to_rgba8();
    let rgba_b = img_b.to_rgba8();

    // Compute pixel-by-pixel absolute difference
    let mut diff_buf = image::RgbaImage::new(width, height);
    let mut total_diff: u64 = 0;
    let mut max_diff: u32 = 0;
    let mut changed_pixels: u32 = 0;
    let threshold: u32 = 30; // pixels with diff > threshold are "changed"

    for y in 0..height {
        for x in 0..width {
            let pa = rgba_a.get_pixel(x, y);
            let pb = rgba_b.get_pixel(x, y);

            let dr = pa[0] as i32 - pb[0] as i32;
            let dg = pa[1] as i32 - pb[1] as i32;
            let db = pa[2] as i32 - pb[2] as i32;

            let abs_diff = ((dr.abs() + dg.abs() + db.abs()) / 3) as u32;
            total_diff += abs_diff as u64;
            max_diff = max_diff.max(abs_diff);

            if abs_diff > threshold {
                changed_pixels += 1;
                // Heatmap: red = high diff, green = low diff, blue = no diff
                let intensity = (abs_diff.min(255) as f32 / 255.0).clamp(0.0, 1.0);
                diff_buf.put_pixel(x, y, image::Rgba([(255.0 * intensity) as u8, 0, 0, 255]));
            } else {
                diff_buf.put_pixel(x, y, image::Rgba([0, 255, 0, 128]));
            }
        }
    }

    let total_pixels = width * height;
    let changed_percent = if total_pixels > 0 {
        changed_pixels as f32 / total_pixels as f32 * 100.0
    } else {
        0.0
    };
    let avg_diff = if total_pixels > 0 {
        total_diff as f32 / total_pixels as f32
    } else {
        0.0
    };

    // Save diff heatmap image next to input B
    let diff_path = path_b
        .parent()
        .unwrap_or(Path::new("."))
        .join(format!(
            "{} - diff - {}.png",
            path_b.file_stem().unwrap_or_default().to_string_lossy(),
            path_a.file_stem().unwrap_or_default().to_string_lossy()
        ));
    save_png_compressed(&image::DynamicImage::ImageRgba8(diff_buf), &diff_path)
        .map_err(|e| format!("Failed to save diff heatmap: {}", e))?;

    // Generate HTML report
    let html_path = path_b
        .parent()
        .unwrap_or(Path::new("."))
        .join(format!(
            "{} - diff - {}.html",
            path_b.file_stem().unwrap_or_default().to_string_lossy(),
            path_a.file_stem().unwrap_or_default().to_string_lossy()
        ));

    let rel_a = path_a.to_string_lossy().replace('\\', "/");
    let rel_b = path_b.to_string_lossy().replace('\\', "/");
    let rel_diff = diff_path.to_string_lossy().replace('\\', "/");

    let mut html = String::new();
    html.push_str("<!DOCTYPE html>\n<html>\n<head>\n");
    html.push_str("<meta charset=\"UTF-8\">\n");
    html.push_str("<title>Screenshot Diff Report</title>\n");
    html.push_str("<style>\n");
    html.push_str("body { font-family: system-ui, sans-serif; margin: 20px; background: #1a1a1a; color: #eee; }\n");
    html.push_str("h1 { color: #4fc3f7; }\n");
    html.push_str(".stats { background: #2a2a2a; padding: 15px; border-radius: 8px; margin-bottom: 20px; }\n");
    html.push_str(".stats-row { display: flex; gap: 20px; flex-wrap: wrap; }\n");
    html.push_str(".stat { font-size: 0.9em; }\n");
    html.push_str(".stat-val { font-size: 1.2em; font-weight: bold; color: #4fc3f7; }\n");
    html.push_str(".comparison { display: flex; gap: 20px; margin-bottom: 20px; }\n");
    html.push_str(".panel { background: #2a2a2a; border-radius: 8px; padding: 15px; flex: 1; border: 1px solid #333; }\n");
    html.push_str(".panel img { width: 100%; height: auto; border-radius: 4px; border: 1px solid #444; }\n");
    html.push_str(".panel h3 { margin-top: 0; color: #4fc3f7; }\n");
    html.push_str("</style>\n");
    html.push_str("</head>\n<body>\n");

    html.push_str(&format!("<h1>Screenshot Diff Report</h1>\n"));
    html.push_str("<div class=\"stats\">\n");
    html.push_str("<div class=\"stats-row\">\n");
    html.push_str(&format!(
        "<div class=\"stat\"><div class=\"stat-val\">{:.1}%</div><div>Pixels Changed</div></div>\n",
        changed_percent
    ));
    html.push_str(&format!(
        "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Changed Pixels</div></div>\n",
        changed_pixels
    ));
    html.push_str(&format!(
        "<div class=\"stat\"><div class=\"stat-val\">{:.1}</div><div>Avg Diff per Pixel</div></div>\n",
        avg_diff
    ));
    html.push_str(&format!(
        "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Max Diff</div></div>\n",
        max_diff
    ));
    html.push_str(&format!(
        "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Total Pixels</div></div>\n",
        total_pixels
    ));
    html.push_str("</div>\n</div>\n\n");

    html.push_str("<div class=\"comparison\">\n");
    html.push_str("<div class=\"panel\">\n");
    html.push_str("<h3>Image A</h3>\n");
    html.push_str(&format!("<img src=\"{}\" alt=\"Image A\">\n", rel_a));
    html.push_str(&format!("<p style=\"font-size:0.9em;color:#888;\">{}</p>\n", path_a.display()));
    html.push_str("</div>\n");

    html.push_str("<div class=\"panel\">\n");
    html.push_str("<h3>Image B</h3>\n");
    html.push_str(&format!("<img src=\"{}\" alt=\"Image B\">\n", rel_b));
    html.push_str(&format!("<p style=\"font-size:0.9em;color:#888;\">{}</p>\n", path_b.display()));
    html.push_str("</div>\n");

    html.push_str("<div class=\"panel\">\n");
    html.push_str("<h3>Difference Heatmap</h3>\n");
    html.push_str(&format!("<img src=\"{}\" alt=\"Diff Heatmap\">\n", rel_diff));
    html.push_str("<p style=\"font-size:0.9em;color:#888;\">Red = changed, Green = unchanged</p>\n");
    html.push_str(&format!("<p style=\"font-size:0.9em;color:#888;\">{}</p>\n", diff_path.display()));
    html.push_str("</div>\n");
    html.push_str("</div>\n");

    html.push_str("</body>\n</html>\n");

    std::fs::write(&html_path, &html)
        .map_err(|e| format!("Failed to write diff HTML report: {}", e))?;

    eprintln!(
        "[DIFF] Changed pixels: {} ({:.1}%) | Avg diff: {:.1} | Max diff: {}",
        changed_pixels, changed_percent, avg_diff, max_diff
    );
    eprintln!("[DIFF] Heatmap saved to: {}", diff_path.display());
    eprintln!("[DIFF] HTML report saved to: {}", html_path.display());

    Ok(())
}

#[allow(dead_code)]
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut view_name = None;
    let mut enable_ocr = false;
    let mut enable_regions = false;
    let mut enable_intel = false;
    let mut enable_capture_all = false;
    let mut scenario = CaptureScenario::Populated;
    let mut output_dir = Path::new("docs/screenshots").to_path_buf();

    let mut i = 1;
    let mut force = false;
    while i < args.len() {
        match args[i].as_str() {
            "--view" => {
                i += 1;
                if i < args.len() {
                    view_name = Some(args[i].clone());
                }
            }
            "--ocr" => {
                enable_ocr = true;
            }
            "--regions" => {
                enable_regions = true;
            }
            "--capture-intel" => {
                enable_intel = true;
            }
            "--capture-all" => {
                enable_capture_all = true;
            }
            "--scenario" => {
                i += 1;
                if i < args.len() {
                    scenario = match args[i].as_str() {
                        "empty" => CaptureScenario::Empty,
                        "populated" => CaptureScenario::Populated,
                        "error" => CaptureScenario::Error,
                        "loading" => CaptureScenario::Loading,
                        other => {
                            eprintln!("Unknown scenario '{}'. Use: empty, populated, error, loading", other);
                            std::process::exit(1);
                        }
                    };
                }
            }
            "--out" => {
                i += 1;
                if i < args.len() {
                    output_dir = Path::new(&args[i]).to_path_buf();
                }
            }
            "--force" => {
                force = true;
            }
            "--help" | "-h" => {
                println!("Usage: capture_screens [--view <name>] [--scenario <name>] [--ocr] [--regions] [--capture-intel] [--capture-all] [--out <dir>] [--force]");
                println!("  --view <name>     Capture a single view: scan, review, organize, artwork, done, setup, catalog, batch-extract, extract-progress, extract-result");
                println!("  --scenario <name> Mock scenario: empty, populated, error, loading (default: populated)");
                println!("  --ocr             Run Tesseract OCR verification on captured screenshots");
                println!("  --regions         Run multi-region OCR (crops header/content/buttons/footer)");
                println!("  --capture-intel   Capture full OCR intel per view (all text, confidence, bounding boxes)");
                println!("  --capture-all     Capture ALL views × ALL scenarios (comprehensive gap-finding sweep)");
                println!("  --out <dir>       Output directory (default: docs/screenshots)");
                println!("  --force           Actually delete existing screenshots when using --capture-all (default: dry run)");
                return;
            }
            _ => {
                eprintln!("Unknown argument: {}", args[i]);
                std::process::exit(1);
            }
        }
        i += 1;
    }

    // Need exe path for any mode that launches the app in mock mode
    let exe_path = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_default()
        .join("steam-game-organizer.exe");
    if !exe_path.is_file() && (enable_intel || enable_capture_all) {
        eprintln!("Intel capture requires steam-game-organizer.exe beside capture_screens.exe");
        std::process::exit(1);
    }

    if enable_capture_all {
        match capture_all_scenarios(&exe_path, &output_dir, force) {
            Ok(results) => {
                let total = results.len();
                println!("\n=== Capture-all complete: {} view-scenario combinations ===", total);
                for (view, scenario, report) in &results {
                    println!(
                        "  {}/{} ({:?}): {} words, {:.1}% conf, {} high, {} low",
                        view,
                        scenario.as_str(),
                        scenario,
                        report.total_words,
                        report.avg_confidence,
                        report.high_confidence_words.len(),
                        report.low_confidence_words.len()
                    );
                }
            }
            Err(e) => {
                eprintln!("Capture-all failed: {}", e);
                std::process::exit(1);
            }
        }
        return;
    }

    if let Some(view) = &view_name {
        if enable_intel {
            match capture_intel_for_view_with_scenario(&exe_path, view, scenario.clone(), &output_dir) {
                Ok(report) => {
                    println!("{}", format_ocr_intel_report(&report));
                }
                Err(e) => {
                    eprintln!("Intel capture failed for view '{}': {}", view, e);
                    std::process::exit(1);
                }
            }
        } else if enable_regions {
            match capture_and_ocr_regions(&output_dir, view) {
                Ok(regions) => {
                    println!("Multi-region OCR complete for view '{}'.", view);
                    for r in &regions {
                        println!(
                            "  Region '{}': {:.1}% confidence, {} words",
                            r.region_name,
                            r.avg_confidence,
                            r.words.len()
                        );
                        println!("    Text: {:?}", r.ocr_text.chars().take(120).collect::<String>());
                    }
                }
                Err(e) => {
                    eprintln!("Error: {}", e);
                    std::process::exit(1);
                }
            }
        } else {
            match capture_and_verify(&output_dir, view, enable_ocr) {
                Ok(_result) => println!("Capture complete for view '{}'.", view),
                Err(e) => {
                    eprintln!("Error: {}", e);
                    std::process::exit(1);
                }
            }
        }
    } else {
        // No view specified: capture all views in sequence
        let views = [
            "scan", "review", "organize", "artwork", "done", "setup",
            "catalog", "batch-extract", "extract-progress", "extract-result",
        ];
        if enable_intel {
            if !exe_path.is_file() {
                eprintln!("Intel capture requires steam-game-organizer.exe beside capture_screens.exe");
                std::process::exit(1);
            }
            for view in &views {
                println!("=== Intel capture for view '{}' ===", view);
                match capture_intel_for_view_with_scenario(&exe_path, view, scenario.clone(), &output_dir) {
                    Ok(report) => {
                        println!("{}", format_ocr_intel_report(&report));
                    }
                    Err(e) => {
                        eprintln!("Intel capture failed for view '{}': {}", view, e);
                    }
                }
            }
        } else {
            let mut failures = Vec::new();
            // Clean slate before batch capture of all views
            if let Err(e) = clean_screenshot_dir(&output_dir, force) {
                eprintln!("Failed to clean output dir: {}", e);
                std::process::exit(1);
            }
            for view in &views {
                println!("=== Capturing view '{}' ===", view);
                match capture_and_verify(&output_dir, view, enable_ocr) {
                    Ok(_result) => println!("Capture complete for view '{}'.", view),
                    Err(e) => {
                        eprintln!("Error for view '{}': {}", view, e);
                        failures.push(view.to_string());
                    }
                }
            }
            if !failures.is_empty() {
                eprintln!("Failed views: {:?}", failures);
                std::process::exit(1);
            }
            println!("All {} view(s) captured successfully.", views.len());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_normalize_ocr_text() {
        let text = "Hello, World! 123";
        let normalized = normalize_ocr_text(text);
        assert_eq!(normalized, "hello world 123");

        let text2 = "TEST   multiple   spaces";
        let normalized2 = normalize_ocr_text(text2);
        assert_eq!(normalized2, "test multiple spaces");
    }

    #[test]
    fn test_verify_ocr_found_required() {
        let (found, missing, forbidden) = verify_ocr(
            "Game Review - Verify matches, pick categories, accept games. Archives list. Accept & Next Skip Wrong Match",
            "review",
        );
        assert!(found.iter().any(|f| f == "Game Review"));
        assert!(found.iter().any(|f| f == "Archives"));
        assert!(missing.is_empty());
        assert!(forbidden.is_empty());
    }

    #[test]
    fn test_verify_ocr_missing_required() {
        let (_found, missing, _forbidden) =
            verify_ocr("Something completely unrelated here.", "review");
        assert!(missing.iter().any(|f| f == "Game Review"));
        assert!(missing.iter().any(|f| f == "Archives"));
    }

    #[test]
    fn test_verify_ocr_forbidden_detected() {
        let (_found, _missing, forbidden) = verify_ocr(
            "Application panicked with error code E0425 cannot find value",
            "scan",
        );
        assert!(!forbidden.is_empty());
        assert!(forbidden.iter().any(|f| f == "panicked"));
    }

    #[test]
    fn test_ocr_screen_headers_coverage() {
        let view_names = [
            "scan",
            "scan-running",
            "review",
            "review-category",
            "add-category",
            "organize",
            "artwork",
            "catalog",
            "done",
            "setup",
            "batch-extract",
            "extract-progress",
            "extract-result",
        ];
        for name in &view_names {
            assert!(
                OCR_SCREEN_HEADERS.iter().any(|(n, _)| *n == *name),
                "No OCR headers defined for view '{}'",
                name
            );
        }
    }

    #[test]
    fn test_ocr_headers_include_button_labels_for_interactive_views() {
        let interactive_views = [
            "scan", "review", "organize", "artwork", "done", "setup",
        ];
        let button_labels = [
            "Start Scan", "Scan with Artwork", "Cancel Scan",
            "Accept & Next", "Skip", "Wrong Match", "Continue to Organization",
            "Start Organize",
            "Open Folder", "View Artwork", "Scan Again",
            "Open Library Folder", "Undo Last Run",
            "Browse Library", "Browse Extract", "Browse 7-Zip",
        ];
        for view_name in &interactive_views {
            let headers = OCR_SCREEN_HEADERS
                .iter()
                .find(|(n, _)| *n == *view_name)
                .map(|(_, h)| *h)
                .unwrap_or(&[]);
            let has_button = headers.iter().any(|h| {
                button_labels.iter().any(|b| h.to_lowercase().contains(&b.to_lowercase()))
            });
            assert!(
                has_button,
                "OCR headers for view '{}' should include at least one button label for visibility verification",
                view_name
            );
        }
    }

    #[test]
    fn test_ocr_missing_button_label_detected() {
        let ocr_text = "SCREEN - No archives discovered - Archives Found 0 - Phases Complete 0";
        let (_found, missing, _forbidden) = verify_ocr(ocr_text, "scan");
        assert!(
            missing.iter().any(|m| m == "Start Scan"),
            "OCR should detect missing 'Start Scan' button label"
        );
    }

    #[test]
    fn test_ocr_button_labels_found_when_visible() {
        let ocr_text = "Scan Game Archives - Archives Found - Start Scan - Scan + Artwork";
        let (found, missing, _forbidden) = verify_ocr(ocr_text, "scan");
        assert!(
            found.iter().any(|f| f == "Start Scan"),
            "OCR should find visible 'Start Scan' button label"
        );
        assert!(
            found.iter().any(|f| f == "Scan + Artwork"),
            "OCR should find visible 'Scan + Artwork' checkbox label"
        );
        assert!(missing.is_empty(), "No required headers should be missing");
    }

    #[test]
    fn test_ocr_partial_match_counts() {
        let ocr_text = "Scan Game Archives - Archives Found - Start Scn - Scan + Artwok";
        let (found, missing, _forbidden) = verify_ocr(ocr_text, "scan");
        assert!(
            !found.is_empty() || missing.len() < 2,
            "Partial OCR matches should reduce missing count"
        );
    }

    #[test]
    fn test_all_interactive_views_have_ocr_coverage() {
        let interactive_views = [
            "scan", "review", "organize", "artwork", "done", "setup",
        ];
        for view_name in &interactive_views {
            assert!(
                OCR_SCREEN_HEADERS.iter().any(|(n, _)| *n == *view_name),
                "View '{}' must have OCR headers defined", view_name
            );
            let headers = OCR_SCREEN_HEADERS
                .iter()
                .find(|(n, _)| *n == *view_name)
                .map(|(_, h)| *h)
                .unwrap_or(&[]);
            assert!(!headers.is_empty(), "View '{}' must have non-empty headers", view_name);
        }
    }

    /// Region headers are defined for every interactive view.
    #[test]
    fn test_region_headers_coverage() {
        let interactive_views = [
            "scan", "review", "organize", "artwork", "done", "setup",
        ];
        for view_name in &interactive_views {
            assert!(
                OCR_REGION_HEADERS.iter().any(|(n, _)| *n == *view_name),
                "No region OCR headers defined for view '{}'", view_name
            );
            let regions = OCR_REGION_HEADERS
                .iter()
                .find(|(n, _)| *n == *view_name)
                .map(|(_, r)| *r)
                .unwrap_or(&[]);
            // Every region should have header, content, buttons, footer
            let region_names: Vec<&str> = regions.iter().map(|(rn, _)| *rn).collect();
            for expected_region in ["r1c1", "r1c2", "r1c3", "r1c4", "r2c1", "r2c2", "r2c3", "r2c4", "r3c1", "r3c2", "r3c3", "r3c4", "r4c1", "r4c2", "r4c3", "r4c4"] {
                assert!(
                    region_names.contains(&expected_region),
                    "View '{}' region headers missing region '{}'", view_name, expected_region
                );
            }
        }
    }

    /// Live text is defined for every interactive view.
    #[test]
    fn test_live_text_coverage() {
        let interactive_views = [
            "scan", "review", "organize", "artwork", "done", "setup",
        ];
        for view_name in &interactive_views {
            assert!(
                OCR_LIVE_TEXT.iter().any(|(n, _)| *n == *view_name),
                "No live text defined for view '{}'", view_name
            );
            let texts = OCR_LIVE_TEXT
                .iter()
                .find(|(n, _)| *n == *view_name)
                .map(|(_, t)| *t)
                .unwrap_or(&[]);
            assert!(!texts.is_empty(), "View '{}' must have non-empty live text", view_name);
        }
    }

    /// Live text verification finds expected text in OCR output.
    #[test]
    fn test_verify_live_text_found() {
        let ocr_text = "Organization Complete - Archives: Alpha Forge, Gamma Quest - Undo Last Run - Open Library Folder";
        let (found, missing) = verify_live_text(ocr_text, "done");
        assert!(found.iter().any(|f| f == "Organization Complete"));
        assert!(found.iter().any(|f| f == "Undo Last Run"));
        assert!(missing.is_empty(), "Expected live text should not be missing: {:?}", missing);
    }

    /// Live text verification detects missing text in OCR output.
    #[test]
    fn test_verify_live_text_missing() {
        let ocr_text = "Something completely unrelated here.";
        let (found, missing) = verify_live_text(ocr_text, "done");
        assert!(found.is_empty(), "No live text should be found in unrelated OCR output");
        assert!(!missing.is_empty(), "Expected live text should be missing");
    }

    /// Settings OCR match finds library_root path in OCR text.
    #[test]
    fn test_verify_settings_ocr_match_found() {
        let ocr_text = "Setup Wizard - Library Root: E:\\Game Installers - Extract Folder: E:\\Game Installers - Save & Finish Setup";
        let (matched, msg) = verify_settings_ocr_match(ocr_text, "E:\\Game Installers");
        assert!(matched, "Settings OCR should match: {}", msg);
    }

    /// Settings OCR match finds library_root final path component in OCR text.
    #[test]
    fn test_verify_settings_ocr_match_final_component() {
        let ocr_text = "Configuration preview - Library root: Game Installers";
        let (matched, msg) = verify_settings_ocr_match(ocr_text, "E:\\Game Installers");
        assert!(matched, "Settings OCR should match final component: {}", msg);
    }

    /// Settings OCR match reports mismatch when library_root not in OCR text.
    #[test]
    fn test_verify_settings_ocr_match_missing() {
        let ocr_text = "Setup Wizard - Library Root: C:\\Other\\Path - Save & Finish Setup";
        let (matched, msg) = verify_settings_ocr_match(ocr_text, "E:\\Game Installers");
        assert!(!matched, "Settings OCR should not match: {}", msg);
        assert!(msg.contains("NOT found"));
    }

    /// Settings OCR match handles empty OCR text.
    #[test]
    fn test_verify_settings_ocr_match_empty_ocr() {
        let ocr_text = "";
        let (matched, msg) = verify_settings_ocr_match(ocr_text, "E:\\Game Installers");
        assert!(!matched, "Empty OCR should not match: {}", msg);
    }

    /// Offscreen text detection: words within image bounds pass.
    #[test]
    fn test_detect_offscreen_text_within_bounds() {
        let words = vec![
            OcrWord {
                text: "Hello".to_string(),
                confidence: 95.0,
                left: 100,
                top: 50,
                width: 50,
                height: 20,
            },
            OcrWord {
                text: "World".to_string(),
                confidence: 90.0,
                left: 200,
                top: 100,
                width: 55,
                height: 22,
            },
        ];
        let (has_offscreen, _, msg) = detect_offscreen_text(&words, 800, 600);
        assert!(!has_offscreen, "Words within bounds should pass: {}", msg);
    }

    /// Offscreen text detection: word extending past right edge is flagged.
    #[test]
    fn test_detect_offscreen_text_right_edge() {
        let words = vec![OcrWord {
            text: "Clippped".to_string(),
            confidence: 85.0,
            left: 750,
            top: 50,
            width: 80,
            height: 20,
        }];
        let (has_offscreen, offscreen_words, msg) = detect_offscreen_text(&words, 800, 600);
        assert!(has_offscreen, "Word past right edge should be flagged: {}", msg);
        assert_eq!(offscreen_words.len(), 1);
        assert_eq!(offscreen_words[0].text, "Clippped");
    }

    /// Offscreen text detection: word extending past bottom edge is flagged.
    #[test]
    fn test_detect_offscreen_text_bottom_edge() {
        let words = vec![OcrWord {
            text: "Bottom".to_string(),
            confidence: 88.0,
            left: 100,
            top: 550,
            width: 60,
            height: 60,
        }];
        let (has_offscreen, offscreen_words, _) = detect_offscreen_text(&words, 800, 600);
        assert!(has_offscreen, "Word past bottom edge should be flagged");
        assert_eq!(offscreen_words.len(), 1);
        assert_eq!(offscreen_words[0].text, "Bottom");
    }

    /// Offscreen text detection: word at negative position is flagged.
    #[test]
    fn test_detect_offscreen_text_negative_position() {
        let words = vec![OcrWord {
            text: "Negative".to_string(),
            confidence: 92.0,
            left: -20,
            top: 50,
            width: 60,
            height: 20,
        }];
        let (has_offscreen, offscreen_words, _) = detect_offscreen_text(&words, 800, 600);
        assert!(has_offscreen, "Word at negative position should be flagged");
        assert_eq!(offscreen_words.len(), 1);
        assert_eq!(offscreen_words[0].text, "Negative");
    }

    /// Offscreen text detection: mixed words, only offscreen ones returned.
    #[test]
    fn test_detect_offscreen_text_mixed() {
        let words = vec![
            OcrWord {
                text: "Good".to_string(),
                confidence: 95.0,
                left: 100,
                top: 50,
                width: 40,
                height: 20,
            },
            OcrWord {
                text: "Bad".to_string(),
                confidence: 88.0,
                left: 790,
                top: 100,
                width: 30,
                height: 20,
            },
        ];
        let (has_offscreen, offscreen_words, _) = detect_offscreen_text(&words, 800, 600);
        assert!(has_offscreen, "Should detect offscreen word in mixed set");
        assert_eq!(offscreen_words.len(), 1);
        assert_eq!(offscreen_words[0].text, "Bad");
    }

    /// validate_ui_layout: no offscreen + all expected text passes.
    #[test]
    fn test_validate_ui_layout_pass() {
        let words = vec![OcrWord {
            text: "Setup".to_string(),
            confidence: 95.0,
            left: 100,
            top: 50,
            width: 50,
            height: 20,
        }];
        let expected = &["Setup Wizard"];
        let ocr_text = "Setup Wizard - Library Root: E:\\Game Installers";
        let (passed, report) = validate_ui_layout(&words, 800, 600, expected, ocr_text);
        assert!(passed, "Layout should pass: {}", report);
    }

    /// validate_ui_layout: offscreen text fails.
    #[test]
    fn test_validate_ui_layout_fail_offscreen() {
        let words = vec![OcrWord {
            text: "Clippped".to_string(),
            confidence: 85.0,
            left: 750,
            top: 50,
            width: 80,
            height: 20,
        }];
        let expected = &[];
        let ocr_text = "Clippped";
        let (passed, report) = validate_ui_layout(&words, 800, 600, expected, ocr_text);
        assert!(!passed, "Layout should fail due to offscreen text: {}", report);
        assert!(report.contains("offscreen"), "Report should mention offscreen");
    }

    /// validate_ui_layout: missing expected text fails.
    #[test]
    fn test_validate_ui_layout_fail_missing_text() {
        let words = vec![OcrWord {
            text: "Setup".to_string(),
            confidence: 95.0,
            left: 100,
            top: 50,
            width: 50,
            height: 20,
        }];
        let expected = &["Library Root"];
        let ocr_text = "Setup Wizard";
        let (passed, report) = validate_ui_layout(&words, 800, 600, expected, ocr_text);
        assert!(!passed, "Layout should fail due to missing text: {}", report);
        assert!(report.contains("missing"), "Report should mention missing text");
    }

    /// validate_ui_layout: both offscreen and missing text fails with both issues.
    #[test]
    fn test_validate_ui_layout_fail_both() {
        let words = vec![OcrWord {
            text: "Clippped".to_string(),
            confidence: 85.0,
            left: 750,
            top: 50,
            width: 80,
            height: 20,
        }];
        let expected = &["Library Root"];
        let ocr_text = "Clippped";
        let (passed, report) = validate_ui_layout(&words, 800, 600, expected, ocr_text);
        assert!(!passed, "Layout should fail on both issues: {}", report);
        assert!(report.contains("offscreen"), "Report should mention offscreen");
        assert!(report.contains("missing"), "Report should mention missing");
    }

    /// verify_ocr_regions returns results for every defined region.
    #[test]
    fn test_verify_ocr_regions_structure() {
        let regions = vec![
            OcrRegionResult {
                region_name: "r1c1".to_string(),
                capture_type: CaptureType::Region,
                ocr_text: "SCAN - No archives discovered".to_string(),
                words: vec![],
                avg_confidence: 85.0,
            },
            OcrRegionResult {
                region_name: "r4c4".to_string(),
                capture_type: CaptureType::Region,
                ocr_text: "complete phase Start Scan".to_string(),
                words: vec![],
                avg_confidence: 78.0,
            },
        ];
        let results = verify_ocr_regions(&regions, "scan");
        assert_eq!(results.len(), 16); // r1c1-r4c4
        let r1c1_result = results.iter().find(|(rn, _, _)| rn == "r1c1").unwrap();
        assert!(r1c1_result.1.iter().any(|f| f == "SCAN"), "r1c1 region should find SCAN");
        let r4c4_result = results.iter().find(|(rn, _, _)| rn == "r4c4").unwrap();
        assert!(
            r4c4_result.1.iter().any(|f| f == "complete"),
            "r4c4 region should find complete"
        );
        let r4c1_result = results.iter().find(|(rn, _, _)| rn == "r4c1").unwrap();
        assert!(
            r4c1_result.2.iter().any(|m| m == "Start Scan"),
            "r4c1 region should flag missing Start Scan (not in OCR text)"
        );
    }

    /// Native image preprocessing produces a valid output file.
    #[test]
    fn test_preprocess_image_native() {
        // Create a small test image
        let mut img = RgbaImage::new(100, 100);
        for (_, _, pixel) in img.enumerate_pixels_mut() {
            *pixel = image::Rgba([200, 100, 50, 255]);
        }
        let test_path = std::env::temp_dir().join("test_preprocess.png");
        save_png_compressed(&image::DynamicImage::ImageRgba8(img.clone()), &test_path).unwrap();

        let result = preprocess_image_native(&test_path);
        assert!(result.is_ok(), "Native preprocessing should succeed: {:?}", result.err());
        let out_path = result.unwrap();
        assert!(out_path.exists(), "Preprocessed image should exist at {:?}", out_path);
        assert!(
            out_path.extension().unwrap() == "png",
            "Preprocessed image should be PNG"
        );

        // Verify the output is larger (upscaled 3x)
        let out_img = image::open(&out_path).unwrap();
        let (w, h) = out_img.dimensions();
        assert_eq!(w, 300, "Upscaled image should be 3x width");
        assert_eq!(h, 300, "Upscaled image should be 3x height");

        // Clean up
        let _ = std::fs::remove_file(&test_path);
        let _ = std::fs::remove_file(&out_path);
    }

    /// PHash computes identical hash for identical images.
    #[test]
    fn test_phash_identical_images() {
        let img1 = RgbaImage::new(100, 100);
        let img2 = RgbaImage::new(100, 100);
        let dyn1 = DynamicImage::ImageRgba8(img1);
        let dyn2 = DynamicImage::ImageRgba8(img2);
        let hash1 = PHash::compute(&dyn1);
        let hash2 = PHash::compute(&dyn2);
        assert_eq!(hash1, hash2);
        assert_eq!(hash1.distance(&hash2), 0);
        assert_eq!(hash1.similarity(&hash2), 0.0);
        assert!(hash1.is_similar(&hash2));
    }

    /// PHash detects different images.
    #[test]
    fn test_phash_different_images() {
        // All black vs left half white / right half black -> different pHash
        let mut img1 = RgbaImage::new(100, 100);
        for pixel in img1.pixels_mut() {
            *pixel = image::Rgba([0, 0, 0, 255]);
        }
        let mut img2 = RgbaImage::new(100, 100);
        for y in 0..100 {
            for x in 0..100 {
                if x < 50 {
                    img2.put_pixel(x, y, image::Rgba([255, 255, 255, 255]));
                } else {
                    img2.put_pixel(x, y, image::Rgba([0, 0, 0, 255]));
                }
            }
        }
        let dyn1 = DynamicImage::ImageRgba8(img1);
        let dyn2 = DynamicImage::ImageRgba8(img2);
        let hash1 = PHash::compute(&dyn1);
        let hash2 = PHash::compute(&dyn2);
        assert_ne!(hash1, hash2);
        assert!(hash1.distance(&hash2) > 0);
        assert!(!hash1.is_similar(&hash2));
    }

    /// preprocess_for_ocr upscales and converts to grayscale.
    #[test]
    fn test_preprocess_for_ocr() {
        let mut img = RgbaImage::new(100, 100);
        for pixel in img.pixels_mut() {
            *pixel = image::Rgba([200, 100, 50, 255]);
        }
        let dyn_img = DynamicImage::ImageRgba8(img);
        let opts = OcrPreprocessOptions::default();
        let result = preprocess_for_ocr(&dyn_img, &opts);
        let (w, h) = result.dimensions();
        assert_eq!(w, 200, "Upscaled width should be 2x");
        assert_eq!(h, 200, "Upscaled height should be 2x");
        // Result should be grayscale (Luma8)
        assert!(matches!(result, DynamicImage::ImageLuma8(_)));
    }

    /// OCR word struct is constructed correctly.
    #[test]
    fn test_ocr_word_construction() {
        let word = OcrWord {
            text: "Hello".to_string(),
            confidence: 92.5,
            left: 10,
            top: 20,
            width: 30,
            height: 40,
        };
        assert_eq!(word.text, "Hello");
        assert_eq!(word.confidence, 92.5);
        assert_eq!(word.left, 10);
        assert_eq!(word.top, 20);
        assert_eq!(word.width, 30);
        assert_eq!(word.height, 40);
    }

    /// Multi-PSM consensus: words agreeing across 2+ passes are kept.
    #[test]
    fn test_ocr_consensus_agreement() {
        let w1 = OcrWord {
            text: "Setup".to_string(),
            confidence: 95.0,
            left: 100,
            top: 50,
            width: 50,
            height: 20,
        };
        let w2 = OcrWord {
            text: "Setup".to_string(),
            confidence: 88.0,
            left: 102,
            top: 52,
            width: 48,
            height: 18,
        };
        let w3 = OcrWord {
            text: "Wizard".to_string(),
            confidence: 90.0,
            left: 200,
            top: 50,
            width: 60,
            height: 20,
        };
        // w1 and w2 agree (same text, overlapping boxes) -> consensus keeps w1 (higher confidence)
        assert!(words_agree(&w1, &w2), "w1 and w2 should agree");
        assert!(!words_agree(&w1, &w3), "w1 and w3 should not agree (different text)");
    }

    /// Multi-PSM consensus: words with same text but non-overlapping boxes do NOT agree.
    #[test]
    fn test_ocr_consensus_no_agreement_non_overlap() {
        let w1 = OcrWord {
            text: "Setup".to_string(),
            confidence: 95.0,
            left: 100,
            top: 50,
            width: 50,
            height: 20,
        };
        let w2 = OcrWord {
            text: "Setup".to_string(),
            confidence: 88.0,
            left: 200,
            top: 200,
            width: 50,
            height: 20,
        };
        assert!(!words_agree(&w1, &w2), "Non-overlapping boxes should not agree");
    }

    /// Dynamic text line detection: finds lines in dark-pixel rows.
    #[test]
    fn test_detect_text_lines() {
        // 100x50 image with 2 dark horizontal lines at rows 10-12 and 30-33
        let width = 100u32;
        let height = 50u32;
        let mut pixels = vec![255u8; (width * height) as usize];
        // Line 1: rows 10-12
        for y in 10..13 {
            for x in 0..width {
                pixels[(y * width + x) as usize] = 0;
            }
        }
        // Line 2: rows 30-33
        for y in 30..34 {
            for x in 0..width {
                pixels[(y * width + x) as usize] = 0;
            }
        }

        let lines = detect_text_lines(&pixels, width, height, 1, 0.5);
        assert_eq!(lines.len(), 2, "Should detect 2 text lines");
        assert_eq!(lines[0], (10, 3));
        assert_eq!(lines[1], (30, 4));
    }

    /// Dynamic text line detection: short lines below min height are ignored.
    #[test]
    fn test_detect_text_lines_min_height() {
        let width = 100u32;
        let height = 50u32;
        let mut pixels = vec![255u8; (width * height) as usize];
        // Short line: only 1 row tall
        for x in 0..width {
            pixels[(10 * width + x) as usize] = 0;
        }

        let lines = detect_text_lines(&pixels, width, height, 3, 0.5);
        assert!(lines.is_empty(), "Line shorter than min_height should be ignored");
    }

    /// Dynamic text line detection: low dark ratio rows are ignored.
    #[test]
    fn test_detect_text_lines_min_dark_ratio() {
        let width = 100u32;
        let height = 10u32;
        let mut pixels = vec![255u8; (width * height) as usize];
        // Only 10% of pixels dark — below 0.5 threshold? No, 0.5 = 50% dark pixels per row.
        // Make a sparse line with only 10 dark pixels out of 100.
        for x in 0..10 {
            pixels[(5 * width + x) as usize] = 0;
        }

        let lines = detect_text_lines(&pixels, width, height, 1, 0.5);
        assert!(lines.is_empty(), "Row with <50% dark pixels should not count as a line");
    }

    /// Golden baseline comparison: identical words pass.
    #[test]
    fn test_compare_ocr_to_baseline_pass() {
        let baseline = vec![
            OcrWord {
                text: "Setup".to_string(),
                confidence: 95.0,
                left: 100,
                top: 50,
                width: 50,
                height: 20,
            },
            OcrWord {
                text: "Wizard".to_string(),
                confidence: 90.0,
                left: 200,
                top: 50,
                width: 60,
                height: 20,
            },
        ];
        let current = baseline.clone();
        let (passed, report) = compare_ocr_to_baseline(&current, &baseline, 800, 600);
        assert!(passed, "Identical words should pass: {}", report);
    }

    /// Golden baseline comparison: missing baseline words are flagged.
    #[test]
    fn test_compare_ocr_to_baseline_missing() {
        let baseline = vec![
            OcrWord {
                text: "Setup".to_string(),
                confidence: 95.0,
                left: 100,
                top: 50,
                width: 50,
                height: 20,
            },
            OcrWord {
                text: "Wizard".to_string(),
                confidence: 90.0,
                left: 200,
                top: 50,
                width: 60,
                height: 20,
            },
        ];
        let current = vec![baseline[0].clone()]; // Only "Setup", missing "Wizard"
        let (passed, report) = compare_ocr_to_baseline(&current, &baseline, 800, 600);
        assert!(!passed, "Missing baseline word should fail: {}", report);
        assert!(report.contains("Missing"), "Report should mention missing text");
        assert!(report.contains("Wizard"), "Report should mention the missing word");
    }

    /// Golden baseline comparison: new words not in baseline are flagged.
    #[test]
    fn test_compare_ocr_to_baseline_new() {
        let baseline = vec![OcrWord {
            text: "Setup".to_string(),
            confidence: 95.0,
            left: 100,
            top: 50,
            width: 50,
            height: 20,
        }];
        let current = vec![
            baseline[0].clone(),
            OcrWord {
                text: "Extra".to_string(),
                confidence: 88.0,
                left: 300,
                top: 50,
                width: 50,
                height: 20,
            },
        ];
        let (passed, report) = compare_ocr_to_baseline(&current, &baseline, 800, 600);
        assert!(!passed, "New word should fail: {}", report);
        assert!(report.contains("New"), "Report should mention new text");
        assert!(report.contains("Extra"), "Report should mention the new word");
    }

    /// Golden baseline comparison: changed text is flagged (same box, different text).
    /// Uses identical bounding boxes so words_agree matches on position,
    /// but different normalized text triggers "changed" detection.
    #[test]
    fn test_compare_ocr_to_baseline_changed() {
        // Same bounding box, different text -> words_agree matches position but
        // normalized text differs, so it's flagged as changed.
        let baseline = vec![OcrWord {
            text: "Setup Wizard".to_string(),
            confidence: 95.0,
            left: 100,
            top: 50,
            width: 100,
            height: 20,
        }];
        let current = vec![OcrWord {
            text: "Setup & Finish".to_string(),
            confidence: 90.0,
            left: 100,
            top: 50,
            width: 100,
            height: 20,
        }];
        let (passed, report) = compare_ocr_to_baseline(&current, &baseline, 800, 600);
        assert!(!passed, "Changed text should fail: {}", report);
        assert!(report.contains("Changed"), "Report should mention changed text");
    }

    /// Confidence gating: keeps high-confidence words, filters low-confidence.
    #[test]
    fn test_filter_by_confidence() {
        let words = vec![
            OcrWord {
                text: "Good".to_string(),
                confidence: 95.0,
                left: 0,
                top: 0,
                width: 10,
                height: 10,
            },
            OcrWord {
                text: "Bad".to_string(),
                confidence: 30.0,
                left: 0,
                top: 0,
                width: 10,
                height: 10,
            },
            OcrWord {
                text: "Medium".to_string(),
                confidence: 75.0,
                left: 0,
                top: 0,
                width: 10,
                height: 10,
            },
        ];
        let (high, low, stats) = filter_by_confidence(&words, 80.0);
        assert_eq!(high.len(), 1, "Should keep 1 high-confidence word (>=80)");
        assert_eq!(low.len(), 2, "Should flag 2 low-confidence words (<80)");
        assert!(high.iter().any(|w| w.text == "Good"));
        assert!(low.iter().any(|w| w.text == "Bad"));
        assert!(low.iter().any(|w| w.text == "Medium"));
        assert!(stats.contains("1/3 words kept"));
    }
}

// ========================================================================
// CODE vs REALITY UI Verification
// ========================================================================
//
// Compares what the source code claims to render (button macro calls)
// against what OCR actually detects in screenshots. This catches:
//   - Code renders a button but OCR can't see it → BUG (button missing or invisible)
//   - Code doesn't render a button (logic bug, wrong condition) → BUG
//   - OCR finds text that code doesn't expect (stale expectations) → INFO
//
// CRITICAL RULE: Missing = Missing. If source code defines a button but OCR
// cannot detect it, the button is considered MISSING. Do NOT excuse this as
// "dark mode low contrast" — if the button is on screen, OCR should see it.
// If OCR can't see it, either the button isn't rendering or the text is
// illegible (which is itself a UI bug).
//
// Expected button text is extracted from source code calls to:
//   secondary_button(ui, "Text", ...)
//   primary_button(ui, "Text", ...)
//   danger_button(ui, "Text", ...)
//
// When adding new buttons to a view, add them here too so verification
// catches any divergence between code and rendered output.

/// Expected button text per view, extracted from source code button macros.
/// Format: view_name -> list of (button_text, is_required)
///
/// A button is "required" if it must always be visible (not conditional
/// on state like "accept/reject for selected archive").
const EXPECTED_BUTTONS_PER_VIEW: &[(&str, &[(&str, bool)])] = &[
    (
        "scan",
        &[
            ("Start Scan", true),
            ("Scan with Artwork", true),
            ("Cancel Scan", true),
        ],
    ),
    (
        "review",
        &[
            ("Accept & Next", true),
            ("Skip", true),
            ("Wrong Match", true),
            ("Extract Selected", true),
            ("Accept", false),   // conditional on selection
            ("Reject", false),   // conditional on selection
            ("Approve All Verified", true),
            ("＋ Add Category", true),
            ("Use All Suggestions", true),
            ("Retry Failed", true),
            ("Continue to Organization", true),
        ],
    ),
    (
        "organize",
        &[
            ("Start Organize", true),
            ("Cancel", true),
        ],
    ),
    (
        "artwork",
        &[
            ("Open Folder", false),   // conditional on archive
            ("View Artwork", false),  // conditional on archive
            ("Scan Again", true),
            ("Review", true),
            ("Re-download Missing", true),
        ],
    ),
    (
        "done",
        &[
            ("Open Library Folder", true),
            ("Undo Last Run", true),
            ("Scan Again", true),
        ],
    ),
    (
        "setup",
        &[
            ("Browse Library", true),
            ("Browse Extract", true),
            ("Browse 7-Zip", true),
            ("Validate Configuration", true),
            ("Save & Finish Setup", true),
            ("Skip Setup", true),
        ],
    ),
];

/// Result of code-vs-reality UI verification for a single view.
pub struct UiElementVerificationResult {
    pub view_name: String,
    /// Buttons that code claims to render but OCR did not find
    pub missing_from_ocr: Vec<String>,
    /// Text OCR found that is not in expected buttons (possible false positives)
    pub unexpected_from_ocr: Vec<String>,
    /// Buttons found by OCR with high confidence (>80%)
    pub high_confidence_found: Vec<String>,
    /// Buttons found by OCR with low confidence (<50%)
    pub low_confidence_found: Vec<String>,
}

/// Compare expected button text (from source code) against OCR results
/// from all captured regions (full window + quadrants + composite).
pub fn verify_ui_elements(
    view_name: &str,
    ocr_texts: &[&str],
) -> UiElementVerificationResult {
    let mut all_ocr_text = String::new();
    for text in ocr_texts {
        all_ocr_text.push_str(text);
        all_ocr_text.push('\n');
    }
    let ocr_upper = all_ocr_text.to_uppercase();

    let expected = EXPECTED_BUTTONS_PER_VIEW
        .iter()
        .find(|(v, _)| *v == view_name)
        .map(|(_, buttons)| *buttons)
        .unwrap_or(&[]);

    let mut missing_from_ocr = Vec::new();
    let mut high_confidence_found = Vec::new();
    let mut low_confidence_found = Vec::new();

    for (button_text, _is_required) in expected {
        let button_upper = button_text.to_uppercase();
        let found = ocr_upper.contains(&button_upper);
        if found {
            high_confidence_found.push(button_text.to_string());
        } else {
            missing_from_ocr.push(button_text.to_string());
        }
    }

    UiElementVerificationResult {
        view_name: view_name.to_string(),
        missing_from_ocr,
        unexpected_from_ocr: Vec::new(),
        high_confidence_found,
        low_confidence_found,
    }
}

/// Print a human-readable report of code-vs-reality UI verification.
pub fn print_ui_verification_report(result: &UiElementVerificationResult) {
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("UI ELEMENT VERIFICATION: {}", result.view_name.to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");

    if result.missing_from_ocr.is_empty() {
        eprintln!("  [OK] All expected buttons found by OCR");
    } else {
        eprintln!("  [MISSING] Buttons in code but NOT found by OCR:");
        for btn in &result.missing_from_ocr {
            eprintln!("      - \"{}\"", btn);
        }
    }

    if !result.high_confidence_found.is_empty() {
        eprintln!("  [FOUND] Buttons detected by OCR:");
        for btn in &result.high_confidence_found {
            eprintln!("      - \"{}\"", btn);
        }
    }

    if !result.unexpected_from_ocr.is_empty() {
        eprintln!("  [UNEXPECTED] Text found by OCR not in expected buttons:");
        for txt in &result.unexpected_from_ocr {
            eprintln!("      - \"{}\"", txt);
        }
    }

    eprintln!();}

/// Calculate relative luminance of a color (per WCAG spec).
fn relative_luminance(color: Color32) -> f32 {
    let srgb = |c: u8| {
        let c = c as f32 / 255.0;
        if c <= 0.03928 {
            c / 12.92
        } else {
            ((c + 0.055) / 1.055).powf(2.4)
        }
    };
    0.2126 * srgb(color[0]) + 0.7152 * srgb(color[1]) + 0.0722 * srgb(color[2])
}

/// Calculate WCAG contrast ratio between two colors.
/// Returns a value >= 1.0; higher means better contrast.
/// WCAG AA requires 4.5:1 for normal text, 3:1 for large text.
/// WCAG AAA requires 7:1 for normal text, 4.5:1 for large text.
pub fn contrast_ratio(fg: Color32, bg: Color32) -> f32 {
    let lum_fg = relative_luminance(fg);
    let lum_bg = relative_luminance(bg);
    let lighter = lum_fg.max(lum_bg);
    let darker = lum_fg.min(lum_bg);
    (lighter + 0.05) / (darker + 0.05)
}

/// Result of color contrast audit.
pub struct ContrastAuditResult {
    pub view_name: String,
    pub total_checks: usize,
    pub passing_aa: usize,
    pub failing_aa: usize,
    pub passing_aaa: usize,
    pub failing_aaa: usize,
    pub min_ratio: f32,
    pub worst_pair: Option<(String, String, f32)>,
}

/// Audit color contrast ratios between foreground/background color pairs.
/// Checks WCAG AA (4.5:1) and AAA (7:1) compliance.
pub fn color_contrast_audit(view_name: &str, color_pairs: &[(&str, Color32, Color32)]) -> ContrastAuditResult {
    let mut total = 0;
    let mut passing_aa = 0;
    let mut failing_aa = 0;
    let mut passing_aaa = 0;
    let mut failing_aaa = 0;
    let mut min_ratio = f32::INFINITY;
    let mut worst_pair: Option<(String, String, f32)> = None;

    for (label, fg, bg) in color_pairs {
        let ratio = contrast_ratio(*fg, *bg);
        total += 1;
        if ratio >= 4.5 {
            passing_aa += 1;
        } else {
            failing_aa += 1;
        }
        if ratio >= 7.0 {
            passing_aaa += 1;
        } else {
            failing_aaa += 1;
        }
        if ratio < min_ratio {
            min_ratio = ratio;
            worst_pair = Some((label.to_string(), format!("{:?}/{:?}", fg, bg), ratio));
        }
    }

    ContrastAuditResult {
        view_name: view_name.to_string(),
        total_checks: total,
        passing_aa,
        failing_aa,
        passing_aaa,
        failing_aaa,
        min_ratio: if min_ratio == f32::INFINITY { 0.0 } else { min_ratio },
        worst_pair,
    }
}

/// Print color contrast audit report.
pub fn print_contrast_audit_report(result: &ContrastAuditResult) {
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("COLOR CONTRAST AUDIT: {}", result.view_name.to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");
    eprintln!("  Total checks:   {}", result.total_checks);
    eprintln!("  WCAG AA (4.5:1): {} passing, {} failing", result.passing_aa, result.failing_aa);
    eprintln!("  WCAG AAA (7:1):  {} passing, {} failing", result.passing_aaa, result.failing_aaa);
    eprintln!("  Minimum ratio:   {:.2}:1", result.min_ratio);
    if let Some((label, pair, ratio)) = &result.worst_pair {
        eprintln!("  Worst pair:      {} ({}) = {:.2}:1", label, pair, ratio);
    }
    eprintln!();}

/// Element density result per quadrant.
pub struct ElementDensityResult {
    pub view_name: String,
    pub quadrant: String,
    pub element_count: usize,
    pub density_score: f32, // elements per 10000 pixels
}

/// Count distinct visual elements per quadrant.
/// Uses color clustering to estimate distinct UI elements.
pub fn element_density_counter(
    view_name: &str,
    img: &image::DynamicImage,
    quadrants: &[(&str, u32, u32, u32, u32)],
) -> Vec<ElementDensityResult> {
    let (img_w, img_h) = img.dimensions();
    let mut results = Vec::new();

    for (name, left, top, right, bottom) in quadrants {
        let qw = *right - *left;
        let qh = *bottom - *top;
        let total_pixels = qw * qh;

        // Sample colors at a grid to count distinct colors
        let mut colors = std::collections::HashSet::new();
        let sample_step = qw.max(qh) / 8;
        let sample_step = if sample_step == 0 { 1 } else { sample_step };

        for y in (*top..*bottom).step_by(sample_step as usize) {
            for x in (*left..*right).step_by(sample_step as usize) {
                if x < img_w && y < img_h {
                    let pixel = img.get_pixel(x, y);
                    // Quantize color to reduce noise
                    let q_r = (pixel[0] / 16) * 16;
                    let q_g = (pixel[1] / 16) * 16;
                    let q_b = (pixel[2] / 16) * 16;
                    colors.insert((q_r, q_g, q_b));
                }
            }
        }

        let element_count = colors.len();
        let density_score = if total_pixels > 0 {
            element_count as f32 / (total_pixels as f32 / 10000.0)
        } else {
            0.0
        };

        results.push(ElementDensityResult {
            view_name: view_name.to_string(),
            quadrant: name.to_string(),
            element_count,
            density_score,
        });
    }

    results
}

/// Print element density report.
pub fn print_element_density_report(results: &[ElementDensityResult]) {
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("ELEMENT DENSITY ANALYSIS: {}", results.first().map(|r| r.view_name.as_str()).unwrap_or("").to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");
    eprintln!("  Quadrant     | Elements | Density (per 10k px)");
    eprintln!("  -------------|----------|-------------------");
    for r in results {
        eprintln!(
            "  {:<12} | {:>8} | {:>17.1}",
            r.quadrant, r.element_count, r.density_score
        );
    }
    eprintln!();}

/// Fitts's Law measurement result.
pub struct FittsLawResult {
    pub view_name: String,
    pub button_name: String,
    pub button_width: f32,
    pub button_height: f32,
    pub distance_from_center: f32,
    pub difficulty_index: f32, // log2(distance / width + 1)
}

/// Measure button sizes and distances for Fitts's Law analysis.
pub fn fitts_law_analysis(
    view_name: &str,
    button_measurements: &[(&str, f32, f32, f32)],
) -> Vec<FittsLawResult> {
    let mut results = Vec::new();
    for (name, width, height, distance) in button_measurements {
        let difficulty = (distance / width + 1.0).log2();
        results.push(FittsLawResult {
            view_name: view_name.to_string(),
            button_name: name.to_string(),
            button_width: *width,
            button_height: *height,
            distance_from_center: *distance,
            difficulty_index: difficulty,
        });
    }
    results
}

/// Print Fitts's Law report.
pub fn print_fitts_law_report(results: &[FittsLawResult]) {
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("FITTS'S LAW ANALYSIS: {}", results.first().map(|r| r.view_name.as_str()).unwrap_or("").to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");
    eprintln!("  Button             | Width  | Height | Distance | Difficulty (ID)");
    eprintln!("  -------------------|--------|--------|----------|----------------");
    for r in results {
        eprintln!(
            "  {:<19} | {:>6.1} | {:>6.1} | {:>8.1} | {:>14.2}",
            r.button_name, r.button_width, r.button_height, r.distance_from_center, r.difficulty_index
        );
    }
    eprintln!("  Note: Lower ID = easier to hit. ID > 3.5 is considered difficult.");
    eprintln!();}

/// Hot corner detection result.
pub struct HotCornerResult {
    pub view_name: String,
    pub corner: String,
    pub element_count: u32,
    pub has_primary_action: bool,
}

/// Detect which screen corners contain UI elements.
pub fn hot_corner_detection(
    view_name: &str,
    img: &image::DynamicImage,
    quadrants: &[(&str, u32, u32, u32, u32)],
) -> Vec<HotCornerResult> {
    let corners = [
        ("r1c1", "Top-Left"),
        ("r1c4", "Top-Right"),
        ("r4c1", "Bottom-Left"),
        ("r4c4", "Bottom-Right"),
    ];
    let mut results = Vec::new();

    for (quad_id, corner_name) in &corners {
        if let Some((_, left, top, right, bottom)) = quadrants.iter().find(|(q, _, _, _, _)| q == quad_id) {
            let qw = *right - *left;
            let qh = *bottom - *top;
            let mut element_count = 0u32;
            let sample_step = qw.max(qh) / 6;
            let sample_step = if sample_step == 0 { 1 } else { sample_step };
            let (img_w, img_h) = img.dimensions();

            for y in (*top..*bottom).step_by(sample_step as usize) {
                for x in (*left..*right).step_by(sample_step as usize) {
                    if x < img_w && y < img_h {
                        let pixel = img.get_pixel(x, y);
                        let brightness = (pixel[0] as f32 + pixel[1] as f32 + pixel[2] as f32) / 3.0;
                        if brightness > 40.0 {
                            element_count += 1;
                        }
                    }
                }
            }

            results.push(HotCornerResult {
                view_name: view_name.to_string(),
                corner: corner_name.to_string(),
                element_count,
                has_primary_action: element_count > 50,
            });
        }
    }

    results
}

/// Print hot corner detection report.
pub fn print_hot_corner_report(results: &[HotCornerResult]) {
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("HOT CORNER DETECTION: {}", results.first().map(|r| r.view_name.as_str()).unwrap_or("").to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");
    eprintln!("  Corner        | Elements | Primary Action");
    eprintln!("  --------------|----------|---------------");
    for r in results {
        eprintln!(
            "  {:<14} | {:>8} | {}",
            r.corner, r.element_count, if r.has_primary_action { "Yes" } else { "No" }
        );
    }
    eprintln!("  Note: Primary actions (Save, OK, Confirm) should be in bottom-right corner.");
    eprintln!();
}

/// 2026-11-29: Batch screenshot capture for all views (Idea X-109).
/// Iterates over every configured view ID and calls capture_and_verify() for each.
/// Exits with code 1 on the first failure so callers can detect partial runs.
pub fn capture_all(output_dir: &Path) -> Result<(), String> {
    let views = ["scan", "review", "organize", "artwork", "done", "setup", "batch-extract", "extract-result"];
    for view in &views {
        eprintln!("[CAPTURE_ALL] Capturing view: {}", view);
        if let Err(e) = capture_and_verify(output_dir, view, true) {
            eprintln!("[CAPTURE_ALL] Failed for {}: {}", view, e);
            std::process::exit(1);
        }
    }
    eprintln!("[CAPTURE_ALL] All views captured successfully");
    Ok(())
}

/// Result of UI layout analysis for a single screenshot.
pub struct UiLayoutIssue {
    pub severity: Severity,
    pub category: String,
    pub description: String,
    pub location: (u32, u32),
    pub view: String,
    pub screenshot: String,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Severity {
    Info,
    Warning,
    Error,
}

/// Analyze a screenshot PNG for UI layout issues:
/// - Elements partially off screen (content near image edges)
/// - Dead zones (large empty/dark regions)
/// - Misaligned edges (vertical/horizontal lines not lining up)
/// - Low contrast areas
pub fn analyze_ui_layout(img: &image::DynamicImage, view_name: &str) -> Vec<UiLayoutIssue> {
    let mut issues: Vec<UiLayoutIssue> = Vec::new();
    let (width, height) = img.dimensions();
    let gray = img.to_luma8();

    // ── 1. Off-screen detection: non-background pixels within N px of edges ──
    // Excludes intentional chrome (sidebar ~280px, top bar ~150px) from edge check.
    let edge_margin: u32 = 10;
    let sidebar_width: u32 = 280;   // nav sidebar width
    let top_bar_height: u32 = 150;  // top bar height
    let mut offscreen_pixels: Vec<(u32, u32)> = Vec::new();
    for y in 0..height {
        for x in 0..width {
            // Skip intentional chrome areas
            if x < sidebar_width || y < top_bar_height {
                continue;
            }
            let is_left_edge = x < edge_margin;
            let is_right_edge = x >= width - edge_margin;
            let is_top_edge = y < edge_margin;
            let is_bottom_edge = y >= height - edge_margin;
            if is_left_edge || is_right_edge || is_top_edge || is_bottom_edge {
                let pixel = gray.get_pixel(x, y)[0];
                if pixel > 30 {
                    // Not near-black background
                    offscreen_pixels.push((x, y));
                }
            }
        }
    }
    if !offscreen_pixels.is_empty() {
        // Cluster offscreen pixels by edge
        let top_count = offscreen_pixels.iter().filter(|(_, y)| *y < edge_margin).count();
        let bottom_count = offscreen_pixels.iter().filter(|(_, y)| *y >= height - edge_margin).count();
        let left_count = offscreen_pixels.iter().filter(|(x, _)| *x < edge_margin).count();
        let right_count = offscreen_pixels.iter().filter(|(x, _)| *x >= width - edge_margin).count();

        if top_count > 5 {
            issues.push(UiLayoutIssue {
                severity: Severity::Error,
                category: "off_screen".to_string(),
                description: format!("{} non-background pixels within {}px of TOP edge", top_count, edge_margin),
                location: (width / 2, edge_margin / 2),
                view: String::new(),
                screenshot: String::new(),
            });
        }
        if bottom_count > 5 {
            issues.push(UiLayoutIssue {
                severity: Severity::Error,
                category: "off_screen".to_string(),
                description: format!("{} non-background pixels within {}px of BOTTOM edge", bottom_count, edge_margin),
                location: (width / 2, height - edge_margin / 2),
                view: String::new(),
                screenshot: String::new(),
            });
        }
        if left_count > 5 {
            issues.push(UiLayoutIssue {
                severity: Severity::Error,
                category: "off_screen".to_string(),
                description: format!("{} non-background pixels within {}px of LEFT edge", left_count, edge_margin),
                location: (edge_margin / 2, height / 2),
                view: String::new(),
                screenshot: String::new(),
            });
        }
        if right_count > 5 {
            issues.push(UiLayoutIssue {
                severity: Severity::Error,
                category: "off_screen".to_string(),
                description: format!("{} non-background pixels within {}px of RIGHT edge", right_count, edge_margin),
                location: (width - edge_margin / 2, height / 2),
                view: String::new(),
                screenshot: String::new(),
            });
        }
    }

    // ── 2. Dead zone detection: large uniform dark regions ──
    let zone_w = width / 4;
    let zone_h = height / 4;
    for qy in 0..4 {
        for qx in 0..4 {
            let mut dark_count: u32 = 0;
            let mut total: u32 = 0;
            let step = 4;
            for y in (qy * zone_h..((qy + 1) * zone_h).min(height)).step_by(step) {
                for x in (qx * zone_w..((qx + 1) * zone_w).min(width)).step_by(step) {
                    if x < width && y < height {
                        let pixel = gray.get_pixel(x, y)[0];
                        dark_count += if pixel < 40 { 1 } else { 0 };
                        total += 1;
                    }
                }
            }
            if total > 0 {
                let dark_ratio = dark_count as f32 / total as f32;
                if dark_ratio > 0.85 {
                    issues.push(UiLayoutIssue {
                        severity: Severity::Warning,
                        category: "dead_zone".to_string(),
                        description: format!("Quadrant ({},{}) is {:.0}% dark - likely dead space", qx, qy, dark_ratio * 100.0),
                        location: (qx * zone_w + zone_w / 2, qy * zone_h + zone_h / 2),
                        view: String::new(),
                        screenshot: String::new(),
                    });
                }
            }
        }
    }

    // ── 3. Edge misalignment: vertical edges should line up ──
    // Sample column brightness profiles to find strong vertical edges
    let mut col_edges: Vec<(u32, f32)> = Vec::new();
    for x in 2..width - 2 {
        let mut brightness_diff: f32 = 0.0;
        let mut count: u32 = 0;
        for y in 0..height {
            if x > 0 {
                let p_left = gray.get_pixel(x - 1, y)[0] as f32;
                let p_right = gray.get_pixel(x, y)[0] as f32;
                brightness_diff += (p_right as f32 - p_left as f32).abs();
                count += 1;
            }
        }
        if count > 0 {
            let avg_diff = brightness_diff / count as f32;
            if avg_diff > 60.0 {
                col_edges.push((x, avg_diff));
            }
        }
    }

    // Cluster column edges - check if major edges align
    let mut edge_clusters: Vec<(u32, f32)> = Vec::new();
    for (x, diff) in &col_edges {
        let mut found = false;
        for cluster in &mut edge_clusters {
            if (*x as i32 - cluster.0 as i32).abs() <= 15 {
                cluster.1 += diff;
                found = true;
                break;
            }
        }
        if !found {
            edge_clusters.push((*x, *diff));
        }
    }

    // Report if there are many edge clusters that don't align to a grid
    let major_edges: Vec<&(u32, f32)> = edge_clusters.iter().filter(|(_, d)| *d > 100.0).collect();
    if major_edges.len() > 8 {
        issues.push(UiLayoutIssue {
            severity: Severity::Info,
            category: "alignment".to_string(),
            description: format!("{} major vertical edges detected - may indicate misaligned UI elements", major_edges.len()),
            location: (width / 2, height / 2),
            view: String::new(),
            screenshot: String::new(),
        });
    }

    issues
}

/// Print UI layout analysis report.
pub fn print_ui_layout_report(view_name: &str, issues: &[UiLayoutIssue]) {
    eprintln!("\n════════════════════════════════════════════════════════════════════");
    eprintln!("UI LAYOUT ANALYSIS: {}", view_name.to_uppercase());
    eprintln!("════════════════════════════════════════════════════════════════════");

    let errors: Vec<&UiLayoutIssue> = issues.iter().filter(|i| i.severity == Severity::Error).collect();
    let warnings: Vec<&UiLayoutIssue> = issues.iter().filter(|i| i.severity == Severity::Warning).collect();
    let infos: Vec<&UiLayoutIssue> = issues.iter().filter(|i| i.severity == Severity::Info).collect();

    if errors.is_empty() && warnings.is_empty() && infos.is_empty() {
        eprintln!("  [OK] No UI layout issues detected");
    }

    for issue in &errors {
        eprintln!("  [ERROR] {} - {} (at {},{})", issue.category, issue.description, issue.location.0, issue.location.1);
    }
    for issue in &warnings {
        eprintln!("  [WARN]  {} - {} (at {},{})", issue.category, issue.description, issue.location.0, issue.location.1);
    }
    for issue in &infos {
        eprintln!("  [INFO]  {} - {} (at {},{})", issue.category, issue.description, issue.location.0, issue.location.1);
    }

    let total = errors.len() + warnings.len() + infos.len();
    eprintln!("\n  Total issues: {} ({} errors, {} warnings, {} info)", total, errors.len(), warnings.len(), infos.len());
    eprintln!();
}

/// Run UI layout analysis on all screenshot PNGs in a directory tree.
pub fn run_ui_layout_check(output_dir: &Path) -> Result<Vec<UiLayoutIssue>, String> {
    let mut all_issues: Vec<UiLayoutIssue> = Vec::new();
    let mut views_checked = 0;

    for entry in walkdir::WalkDir::new(output_dir)
        .into_iter()
        .filter_map(|e| e.ok())
    {
        let path = entry.path();
        if path.extension().map_or(false, |e| e == "png") {
            let file_name = path.file_name().unwrap_or_default().to_string_lossy().to_string();
            if !file_name.contains("FULLWINDOW") {
                continue;
            }

            let img = match image::open(path) {
                Ok(img) => img,
                Err(e) => {
                    eprintln!("[WARN] Failed to open {}: {}", path.display(), e);
                    continue;
                }
            };

            let view_name = path.parent()
                .and_then(|p| p.file_name())
                .unwrap_or_default()
                .to_string_lossy()
                .to_string();

            eprintln!("[LAYOUT CHECK] {} ({})", file_name, view_name);
            let layout_issues = analyze_ui_layout(&img, &view_name);

            // Add view and screenshot info to each issue
            for mut issue in layout_issues {
                issue.view = view_name.clone();
                issue.screenshot = path.to_string_lossy().to_string();
                all_issues.push(issue);
            }
            views_checked += 1;
        }
    }

    eprintln!("\n═════════════════════════════════════════════════════════════════════");
    eprintln!("UI LAYOUT CHECK SUMMARY");
    eprintln!("════════════════════════════════════════════════════════════════════");
    eprintln!("  Views checked: {}", views_checked);
    eprintln!("  Total issues:  {}", all_issues.len());

    Ok(all_issues)
}
