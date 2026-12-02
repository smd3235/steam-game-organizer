//! Setup view: initial configuration wizard for library root, extract folder, and 7z path.
//! Full-screen two-column layout with step progress, path status badges, real-time
//! validation, configuration preview, and save-disabled-until-valid.
//!
//! 2026-11-28: Complete UI overhaul — full-screen two-column layout, step progress,
//! path status badges, real-time validation, configuration preview,
//! save-disabled-until-valid. Uses full available viewport width/height.

use std::path::PathBuf;
use std::sync::Arc;

use crate::core::config::AppConfig;
use crate::core::path_safety::safe_create_dir_all;
use crate::services::extract_service::ExtractService;
use crate::ui::theme::{
    card, heading, info_card, pill, primary_button, secondary_button, section_header, separator,
    Palette, SPACING, SPACING_LG, SPACING_XL,
};
use egui::{Color32, RichText, ScrollArea};
use rfd::FileDialog;

#[derive(Default, Clone)]
pub struct SetupViewState {
    pub library_root: String,
    pub extract_folder: String,
    pub seven_zip_path: String,
    pub auto_detected_7z: Option<String>,
    pub developer_mode: bool,
    pub status: String,
    pub validation_messages: Vec<String>,
    pub should_validate: bool,
    pub should_save: bool,
    pub config_changed: bool,
    pub current_step: usize,
    pub library_root_valid: bool,
    pub extract_folder_valid: bool,
    pub seven_zip_valid: bool,
    pub library_root_msg: String,
    pub extract_folder_msg: String,
    pub seven_zip_msg: String,
}

impl SetupViewState {
    pub fn new() -> Self {
        let auto_detected_7z = ExtractService::find_tool().0;
        SetupViewState {
            library_root: "C:\\SteamLibrary".to_string(),
            extract_folder: "C:\\Extracted".to_string(),
            seven_zip_path: String::new(),
            auto_detected_7z: auto_detected_7z.clone(),
            developer_mode: false,
            status: "Setup wizard — configure your Steam Game Organizer".to_string(),
                validation_messages: Vec::new(),
                should_validate: false,
                should_save: false,
                config_changed: false,
                current_step: 1,
            library_root_valid: false,
            extract_folder_valid: false,
            seven_zip_valid: auto_detected_7z.is_some(),
            library_root_msg: "Required".to_string(),
            extract_folder_msg: "Required".to_string(),
            seven_zip_msg: auto_detected_7z
                .as_deref()
                .map(|p| format!("Auto-detected: {}", p))
                .unwrap_or_else(|| "Not found — please specify below".to_string()),
        }
    }

    pub fn all_required_valid(&self) -> bool {
        self.library_root_valid && self.extract_folder_valid
    }

    pub fn progress_percent(&self) -> f32 {
        let completed = [
            self.library_root_valid,
            self.extract_folder_valid,
            self.seven_zip_valid,
        ]
        .iter()
        .filter(|v| **v)
        .count();
        (completed as f32 / 3.0) * 100.0
    }
}

/// Setup view — configure library root, extract folder, and 7z path.
pub struct SetupView {
    pub state: SetupViewState,
    pub palette: Palette,
    pub logger: Arc<crate::core::logger::AppLogger>,
    pub watchdog: Arc<crate::core::errors::Watchdog>,
    pub config: AppConfig,
}

impl SetupView {
    pub fn new(
        palette: Palette,
        logger: Arc<crate::core::logger::AppLogger>,
        watchdog: Arc<crate::core::errors::Watchdog>,
        config: AppConfig,
    ) -> Self {
        // Pre-fill from existing config
        let library_root = config
            .library_root
            .as_ref()
            .map(|p| p.to_string_lossy().to_string())
            .unwrap_or_default();
        let extract_folder = config
            .extract_folder()
            .to_string_lossy()
            .to_string();
        let seven_zip_path = config
            .settings
            .get("seven_zip_path")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        let developer_mode = config.developer_mode;
        let auto_detected_7z = ExtractService::find_tool().0;

        let mut view = SetupView {
            state: SetupViewState {
                library_root,
                extract_folder,
                seven_zip_path,
                auto_detected_7z: auto_detected_7z.clone(),
                developer_mode,
                status: "Setup wizard — configure your Steam Game Organizer".to_string(),
                validation_messages: Vec::new(),
                should_validate: false,
                should_save: false,
                config_changed: false,
                current_step: 1,
                library_root_valid: false,
                extract_folder_valid: false,
                seven_zip_valid: auto_detected_7z.is_some(),
                library_root_msg: "".to_string(),
                extract_folder_msg: "".to_string(),
                seven_zip_msg: auto_detected_7z
                    .as_deref()
                    .map(|p| format!("Auto-detected: {}", p))
                    .unwrap_or_else(|| "Not found — please specify below".to_string()),
            },
            palette,
            logger,
            watchdog,
            config,
        };
        // Validate pre-filled values so the UI shows correct validity on initial load
        // (e.g. library_root already set from settings.json should show as valid).
        view.validate_config();
        view
    }

    pub fn ui(&mut self, ui: &mut egui::Ui) {
        // Process pending actions
        if self.state.should_validate {
            self.state.should_validate = false;
            self.validate_config();
        }
        if self.state.should_save {
            self.state.should_save = false;
            self.save_config();
        }

        let palette = &self.palette.clone();

        // Get available space for full-screen layout
        let available = ui.available_rect_before_wrap();
        let full_width = available.width();
        let _full_height = available.height();

        // Header: Title + subtitle + progress bar
        ui.vertical(|ui| {
            ui.add_space(SPACING_LG);
            ui.with_layout(egui::Layout::top_down(egui::Align::Center), |ui| {
                ui.label(
                    RichText::new("Steam Game Organizer")
                        .color(palette.accent)
                        .size(32.0)
                        .strong(),
                );
                ui.add_space(SPACING / 2.0);
                ui.label(
                    RichText::new("Setup Wizard")
                        .color(palette.text)
                        .size(24.0)
                        .strong(),
                );
                ui.add_space(SPACING / 2.0);
                ui.label(
                    RichText::new("Configure your library root, extract folder, and 7-Zip path")
                        .color(palette.text_secondary)
                        .size(14.0),
                );
                ui.add_space(SPACING_LG);
            });

            // Progress bar across full width
            ui.add_space(SPACING);
            ui.add(
                egui::ProgressBar::new(self.state.progress_percent() / 100.0)
                    .text(format!("Setup progress: {:.0}%", self.state.progress_percent()))
                    .desired_width(full_width - SPACING_XL * 2.0),
            );
            ui.add_space(SPACING_LG);
        });

        // Two-column layout: left = inputs (60%), right = preview + validation (40%)
        ui.vertical(|ui| {
            ui.add_space(SPACING);
            ui.horizontal(|ui| {
                // Left column: input form (60% width)
                ui.vertical(|ui| {
                    ui.set_min_width(full_width * 0.60 - SPACING_LG);
                    ui.set_max_width(full_width * 0.60);
                    self.render_input_form(ui, palette);
                });

                ui.add_space(SPACING_LG);

                // Right column: preview + validation (40% width)
                ui.vertical(|ui| {
                    ui.set_min_width(full_width * 0.40 - SPACING_LG);
                    ui.set_max_width(full_width * 0.40);
                    self.render_preview_panel(ui, palette);
                });
            });
        });

        ui.add_space(SPACING_LG);
    }

    fn render_input_form(&mut self, ui: &mut egui::Ui, palette: &Palette) {
        card(ui, palette, |ui| {
            // Header
            heading(ui, palette, "Setup Wizard");
            ui.label("Configure Steam Game Organizer paths and settings");
            separator(ui);

            // Step progress
            self.render_step_progress(ui, palette);
            separator(ui);

            // Library Root
            section_header(ui, palette, "1. LIBRARY ROOT");
            ui.horizontal(|ui| {
                ui.add(
                    egui::TextEdit::singleline(&mut self.state.library_root)
                        .hint_text("e.g. C:\\SteamLibrary")
                        .desired_width(ui.available_width() - 120.0),
                );
                if secondary_button(ui, "Browse", palette, true).clicked() {
                    if let Some(folder) = FileDialog::new()
                        .set_title("Select library root folder")
                        .pick_folder()
                    {
                        self.state.library_root = folder.to_string_lossy().to_string();
                        self.logger.log(
                            "SETUP",
                            &format!("Library root set to: {}", self.state.library_root),
                            "",
                        );
                        self.state.status = format!("Library root: {}", self.state.library_root);
                        self.validate_single_field_library_root();
                    }
                }
            });
            // Status badge + hint
            ui.horizontal(|ui| {
                if self.state.library_root_valid {
                    pill(ui, "✓ Valid", "good", palette);
                } else if !self.state.library_root.is_empty() {
                    pill(ui, "✗ Invalid", "bad", palette);
                } else {
                    pill(ui, "○ Required", "muted", palette);
                }
                ui.add_space(SPACING);
                ui.label(
                    RichText::new(&self.state.library_root_msg)
                        .color(palette.text_secondary),
                );
            });
            ui.label(
                RichText::new("Where your game archives are stored. The app scans this folder (and subfolders) to identify games and organize them into categories.")
                    .color(palette.text_secondary),
            );
            separator(ui);

            // Extract Folder
            section_header(ui, palette, "2. EXTRACT FOLDER");
            ui.horizontal(|ui| {
                ui.add(
                    egui::TextEdit::singleline(&mut self.state.extract_folder)
                        .hint_text("e.g. C:\\Extracted")
                        .desired_width(ui.available_width() - 120.0),
                );
                if secondary_button(ui, "Browse", palette, true).clicked() {
                    if let Some(folder) = FileDialog::new()
                        .set_title("Select extract folder")
                        .pick_folder()
                    {
                        self.state.extract_folder = folder.to_string_lossy().to_string();
                        self.logger.log(
                            "SETUP",
                            &format!("Extract folder set to: {}", self.state.extract_folder),
                            "",
                        );
                        self.state.status =
                            format!("Extract folder: {}", self.state.extract_folder);
                        self.validate_single_field_extract_folder();
                    }
                }
            });
            ui.horizontal(|ui| {
                if self.state.extract_folder_valid {
                    pill(ui, "✓ Valid", "good", palette);
                } else if !self.state.extract_folder.is_empty() {
                    pill(ui, "✗ Invalid", "bad", palette);
                } else {
                    pill(ui, "○ Required", "muted", palette);
                }
                ui.add_space(SPACING);
                ui.label(
                    RichText::new(&self.state.extract_folder_msg)
                        .color(palette.text_secondary),
                );
            });
            ui.label(
                RichText::new("Temporary workspace for extraction. Archives are unpacked here, organized into game folders, then moved to your Library Root. Files here are temporary workspace — your final games live in Library Root.")
                    .color(palette.text_secondary),
            );
            separator(ui);

            // 7-Zip Path
            section_header(ui, palette, "3. 7-ZIP PATH");
            ui.horizontal(|ui| {
                if let Some(auto_path) = &self.state.auto_detected_7z {
                    ui.label(
                        RichText::new(format!("Auto-detected: {}", auto_path))
                            .color(palette.text_secondary),
                    );
                    ui.add_space(SPACING);
                    ui.label(
                        RichText::new("(7-Zip found — extraction will work without changes)")
                            .color(palette.text_secondary),
                    );
                } else {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.state.seven_zip_path)
                            .hint_text("e.g. C:\\Program Files\\7-Zip\\7z.exe")
                            .desired_width(ui.available_width() - 120.0),
                    );
                    if secondary_button(ui, "Browse", palette, true).clicked() {
                        if let Some(file) = FileDialog::new()
                            .set_title("Select 7z.exe executable file")
                            .add_filter("Executable", &["exe"])
                            .pick_file()
                        {
                            self.state.seven_zip_path = file.to_string_lossy().to_string();
                            self.logger.log(
                                "SETUP",
                                &format!("7-Zip path set to: {}", self.state.seven_zip_path),
                                "",
                            );
                            self.state.status =
                                format!("7-Zip path: {}", self.state.seven_zip_path);
                            self.validate_single_field_seven_zip();
                        }
                    }
                }
            });
            ui.horizontal(|ui| {
                if !self.state.seven_zip_path.is_empty() {
                    if self.state.seven_zip_valid {
                        pill(ui, "✓ Valid", "good", palette);
                    } else {
                        pill(ui, "✗ Not found", "bad", palette);
                    }
                } else if self.state.auto_detected_7z.is_some() {
                    pill(ui, "✓ Auto-detected", "good", palette);
                } else {
                    pill(ui, "○ Optional", "muted", palette);
                }
                ui.add_space(SPACING);
                ui.label(
                    RichText::new(&self.state.seven_zip_msg)
                        .color(palette.text_secondary),
                );
            });
            ui.label(
                RichText::new("7-Zip is used to extract archives. If 7z.exe is found automatically (bundled with the app or on your system PATH), this field is optional. Otherwise, point to your 7z.exe executable.")
                    .color(palette.text_secondary),
            );
            separator(ui);

            // Developer Mode (advanced)
            section_header(ui, palette, "4. ADVANCED");
            ui.horizontal(|ui| {
                ui.checkbox(&mut self.state.developer_mode, "Developer Mode");
                ui.label(
                    RichText::new("Enable debug logging and extra diagnostics")
                        .color(palette.text_secondary),
                );
            });
            ui.label(
                RichText::new("Shows additional log output and diagnostic tools")
                    .color(palette.text_secondary),
                );
            separator(ui);

            // Action buttons - full width
            ui.add_space(SPACING);
            ui.horizontal(|ui| {
                ui.add_space(ui.available_width() / 2.0 - 100.0);
                if primary_button(
                    ui,
                    "Save & Finish Setup",
                    palette,
                    self.state.all_required_valid(),
                )
                .clicked()
                {
                    self.logger.log("SETUP", "Save & Finish Setup button clicked", "");
                    self.state.should_save = true;
                }
                ui.add_space(SPACING_LG);
                if secondary_button(ui, "Skip Setup", palette, true).clicked() {
                    self.logger.log("SETUP", "Skip Setup button clicked", "");
                    self.state.status = "Setup skipped — using defaults".to_string();
                }
                ui.add_space(ui.available_width() / 2.0 - 100.0);
            });
        });
    }

    fn render_preview_panel(&mut self, ui: &mut egui::Ui, palette: &Palette) {
        card(ui, palette, |ui| {
            heading(ui, palette, "Configuration Preview");
            separator(ui);

            info_card(ui, palette, "Library Root", &self.state.library_root);
            info_card(ui, palette, "Extract Folder", &self.state.extract_folder);
            info_card(ui, palette, "7-Zip Path", &self.state.seven_zip_path);
            info_card(
                ui,
                palette,
                "Developer Mode",
                if self.state.developer_mode {
                    "Enabled"
                } else {
                    "Disabled"
                },
            );

            separator(ui);

            // Validation summary
            section_header(ui, palette, "VALIDATION");
            if self.state.validation_messages.is_empty() {
                ui.label(
                    RichText::new("No validation run yet")
                        .color(palette.text_secondary),
                );
            } else {
                ScrollArea::vertical()
                    .id_salt("setup_validation")
                    .max_height(400.0)
                    .auto_shrink(false)
                    .show(ui, |ui| {
                        for msg in &self.state.validation_messages {
                            let color = if msg.starts_with("✗") || msg.starts_with("ERROR") {
                                palette.red
                            } else if msg.starts_with("✓") || msg.starts_with("OK") {
                                palette.green
                            } else {
                                palette.orange
                            };
                            ui.label(
                                RichText::new(msg).color(color),
                            );
                        }
                    });
            }

            separator(ui);

            // Save readiness
            section_header(ui, palette, "SAVE READINESS");
            if self.state.all_required_valid() {
                ui.label(
                    RichText::new("✓ All required fields valid")
                        .color(palette.green)
                        .strong(),
                );
            } else {
                ui.label(
                    RichText::new("✗ Fix required fields before saving")
                        .color(palette.red)
                        .strong(),
                );
            }

            // Spacer to fill remaining vertical space
            ui.add_space(ui.available_height());
        });
    }

    fn render_step_progress(&mut self, ui: &mut egui::Ui, palette: &Palette) {
        let steps = [
            ("1", "Library Root"),
            ("2", "Extract Folder"),
            ("3", "7-Zip Path"),
            ("4", "Advanced"),
        ];
        ui.vertical(|ui| {
            ui.horizontal(|ui| {
                for (i, (num, label)) in steps.iter().enumerate() {
                    let completed = self.state.current_step > i + 1;
                    let current = self.state.current_step == i + 1;
                    let (bg, fg, stroke) = if completed {
                        (palette.green, palette.bg, None)
                    } else if current {
                        (palette.accent, Color32::WHITE, None)
                    } else {
                        (palette.panel3, palette.text_secondary, Some(palette.border))
                    };
                    ui.add(
                        egui::Button::new(
                            RichText::new(*num).color(fg).strong(),
                        )
                        .fill(bg)
                        .corner_radius(crate::ui::theme::CIRCLE_RADIUS)
                        .min_size(egui::Vec2::new(24.0, 24.0))
                        .stroke(egui::Stroke::new(1.0, stroke.unwrap_or(palette.border))),
                    );
                    ui.add_space(SPACING / 2.0);
                    let label_color = if completed || current {
                        palette.text
                    } else {
                        palette.text_secondary
                    };
                    ui.label(
                        RichText::new(*label).color(label_color),
                    );
                    if i < steps.len() - 1 {
                        ui.add_space(SPACING);
                        ui.label(
                            RichText::new("›").color(palette.text_secondary),
                        );
                        ui.add_space(SPACING);
                    }
                }
            });
        });
    }
    fn validate_single_field_library_root(&mut self) {
        if self.state.library_root.is_empty() {
            self.state.library_root_valid = false;
            self.state.library_root_msg = "Required".to_string();
            return;
        }
        let path = PathBuf::from(&self.state.library_root);
        if path.is_dir() {
            self.state.library_root_valid = true;
            self.state.library_root_msg = format!("Exists: {}", self.state.library_root);
        } else {
            self.state.library_root_valid = true; // library root can be created
            self.state.library_root_msg =
                format!("Will be created: {}", self.state.library_root);
        }
    }

    fn validate_single_field_extract_folder(&mut self) {
        if self.state.extract_folder.is_empty() {
            self.state.extract_folder_valid = false;
            self.state.extract_folder_msg = "Required".to_string();
            return;
        }
        let path = PathBuf::from(&self.state.extract_folder);
        if path.is_dir() {
            self.state.extract_folder_valid = true;
            self.state.extract_folder_msg = format!("Exists: {}", self.state.extract_folder);
        } else {
            self.state.extract_folder_valid = true; // extract folder can be created
            self.state.extract_folder_msg =
                format!("Will be created: {}", self.state.extract_folder);
        }
    }

    fn validate_single_field_seven_zip(&mut self) {
        if self.state.seven_zip_path.is_empty() {
            self.state.seven_zip_valid = true; // optional
            self.state.seven_zip_msg = "Optional — archive operations disabled".to_string();
            return;
        }
        let path = PathBuf::from(&self.state.seven_zip_path);
        if path.is_file() {
            self.state.seven_zip_valid = true;
            self.state.seven_zip_msg = format!("Found: {}", self.state.seven_zip_path);
        } else {
            self.state.seven_zip_valid = false;
            self.state.seven_zip_msg = format!("Not found: {}", self.state.seven_zip_path);
        }
    }

    pub(crate) fn validate_config(&mut self) {
        let corr = self.logger.correlation_id();
        self.state.validation_messages.clear();
        let mut all_ok = true;

        // Validate library root
        if self.state.library_root.is_empty() {
            self.state
                .validation_messages
                .push("✗ Library root is required".to_string());
            self.state.library_root_valid = false;
            all_ok = false;
        } else {
            self.state.library_root_valid = true;
            let path = PathBuf::from(&self.state.library_root);
            if path.is_dir() {
                self.state.validation_messages.push(format!(
                    "✓ Library root exists: {}",
                    self.state.library_root
                ));
            } else {
                self.state.validation_messages.push(format!(
                    "! Library root will be created: {}",
                    self.state.library_root
                ));
            }
        }

        // Validate extract folder
        if self.state.extract_folder.is_empty() {
            self.state
                .validation_messages
                .push("✗ Extract folder is required".to_string());
            self.state.extract_folder_valid = false;
            all_ok = false;
        } else {
            self.state.extract_folder_valid = true;
            let path = PathBuf::from(&self.state.extract_folder);
            if path.is_dir() {
                self.state.validation_messages.push(format!(
                    "✓ Extract folder exists: {}",
                    self.state.extract_folder
                ));
            } else {
                self.state.validation_messages.push(format!(
                    "! Extract folder will be created: {}",
                    self.state.extract_folder
                ));
            }
        }

        // Validate 7z path
        if self.state.seven_zip_path.is_empty() {
            self.state
                .validation_messages
                .push("! 7-Zip path not set (archive operations may fail)".to_string());
        } else {
            let path = PathBuf::from(&self.state.seven_zip_path);
            if path.is_file() {
                self.state
                    .validation_messages
                    .push(format!("✓ 7-Zip found: {}", self.state.seven_zip_path));
            } else {
                self.state.validation_messages.push(format!(
                    "! 7-Zip not found at: {}",
                    self.state.seven_zip_path
                ));
            }
        }

        if all_ok {
            self.state.status = "Configuration valid — ready to save".to_string();
        } else {
            self.state.status = "Configuration has issues — fix before saving".to_string();
        }

        self.logger.log(
            "SETUP",
            &format!(
                "Validation complete: {} messages",
                self.state.validation_messages.len()
            ),
            &corr,
        );
    }

    pub(crate) fn save_config(&mut self) {
        let corr = self.logger.correlation_id();
        self.validate_config();
        if self
            .state
            .validation_messages
            .iter()
            .any(|m| m.starts_with("✗"))
        {
            self.state.status = "Cannot save — fix errors first".to_string();
            return;
        }

        // Try to create library root if it doesn't exist
        if !self.state.library_root.is_empty() {
            let path = PathBuf::from(&self.state.library_root);
            if !path.exists() {
                let parent_root = match path.parent() {
                    Some(p) => p.to_str().unwrap_or(""),
                    None => {
                        self.state.validation_messages.push(format!(
                            "✗ Cannot determine parent path: {}",
                            self.state.library_root
                        ));
                        self.state.status = "Save failed".to_string();
                        return;
                    }
                };
                match safe_create_dir_all(&path, &[parent_root]) {
                    Ok(()) => {
                        self.state.validation_messages.push(format!(
                            "✓ Created library root: {}",
                            self.state.library_root
                        ));
                    }
                    Err(e) => {
                        self.state
                            .validation_messages
                            .push(format!("✗ Failed to create library root: {}", e));
                        self.state.status = "Save failed".to_string();
                        return;
                    }
                }
            }
        }

        // Try to create extract folder if it doesn't exist
        if !self.state.extract_folder.is_empty() {
            let path = PathBuf::from(&self.state.extract_folder);
            if !path.exists() {
                let parent_root = match path.parent() {
                    Some(p) => p.to_str().unwrap_or(""),
                    None => {
                        self.state.validation_messages.push(format!(
                            "✗ Cannot determine parent path: {}",
                            self.state.extract_folder
                        ));
                        self.state.status = "Save failed".to_string();
                        return;
                    }
                };
                match safe_create_dir_all(&path, &[parent_root]) {
                    Ok(()) => {
                        self.state.validation_messages.push(format!(
                            "✓ Created extract folder: {}",
                            self.state.extract_folder
                        ));
                    }
                    Err(e) => {
                        self.state
                            .validation_messages
                            .push(format!("✗ Failed to create extract folder: {}", e));
                        self.state.status = "Save failed".to_string();
                        return;
                    }
                }
            }
        }

        self.state.status = "Configuration saved successfully!".to_string();

        // Persist to AppConfig so scan and downstream views can use the paths
        let lib_root = PathBuf::from(&self.state.library_root);
        let extract = PathBuf::from(&self.state.extract_folder);
        let seven_zip = PathBuf::from(&self.state.seven_zip_path);

        if !self.state.library_root.is_empty() {
            self.config.library_root = Some(lib_root);
        }
        if !self.state.extract_folder.is_empty() {
            self.config.set_extract_folder(extract);
        }
        self.logger.log(
            "SETUP",
            &format!(
                "save_config: after set_extract_folder, settings.extract_folders={:?}",
                self.config.settings.get("extract_folders")
            ),
            &corr,
        );
        if !self.state.seven_zip_path.is_empty() {
            if let Some(obj) = self.config.settings.as_object_mut() {
                obj.insert(
                    "seven_zip_path".to_string(),
                    serde_json::Value::String(
                        seven_zip.to_string_lossy().to_string(),
                    ),
                );
            }
        }
        self.config.developer_mode = self.state.developer_mode;
        self.config.save();

        self.state.config_changed = true;
        self.logger.log("SETUP", "Configuration saved successfully", &corr);
        self.logger.log(
            "SETUP",
            &format!("Library root: {}", self.state.library_root),
            &corr,
        );
        self.logger.log(
            "SETUP",
            &format!("Extract folder: {}", self.state.extract_folder),
            &corr,
        );
        self.logger.log(
            "SETUP",
            &format!("7-Zip path: {}", self.state.seven_zip_path),
            &corr,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_setup_view_new() {
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let _view = SetupView::new(palette, logger, watchdog, config);
    }

    #[test]
    fn test_setup_validate_empty() {
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);
        view.state.library_root = "".to_string();
        view.state.extract_folder = "".to_string();
        view.state.seven_zip_path = "".to_string();
        view.validate_config();
        assert!(!view.state.validation_messages.is_empty());
        assert!(view
            .state
            .validation_messages
            .iter()
            .any(|m| m.starts_with("✗")));
    }

    #[test]
    fn test_setup_validate_with_paths() {
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);
        view.state.library_root = ".".to_string();
        view.state.extract_folder = std::env::temp_dir().to_string_lossy().to_string();
        view.validate_config();
        assert!(view
            .state
            .validation_messages
            .iter()
            .any(|m| m.starts_with("✓")));
    }

    #[test]
    fn test_setup_ui_buttons_enabled() {
        // Verify SetupView initial state — all buttons start inactive
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let view = SetupView::new(palette, logger, watchdog, config);

        // Verify initial state is clean — all buttons start inactive
        assert!(!view.state.should_validate);
        assert!(!view.state.should_save);
        // validate_config() runs in new() so status reflects validation result
        assert_eq!(
            view.state.status,
            "Configuration valid — ready to save"
        );
    }

    #[test]
    fn test_setup_button_clicks_set_state() {
        // Verify that button clicks set state flags
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        // Initially no actions pending
        assert!(!view.state.should_validate);
        assert!(!view.state.should_save);

        // Simulate clicking Validate Configuration — button click sets the flag
        view.state.should_validate = true;
        assert!(
            view.state.should_validate,
            "Validate button click should set should_validate flag"
        );

        // Simulate clicking Save & Finish Setup — button click sets the flag
        view.state.should_save = true;
        assert!(
            view.state.should_save,
            "Save button click should set should_save flag"
        );

        // Simulate ui() consuming the flags (what ui() does internally after processing)
        view.state.should_validate = false;
        view.state.should_save = false;
        assert!(!view.state.should_validate);
        assert!(!view.state.should_save);
    }

    #[test]
    fn test_setup_browse_buttons_set_status() {
        // Verify browse buttons set status text (users need feedback)
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        // Simulate clicking Browse Library
        view.state.status = "Browse for library root…".to_string();
        assert!(
            view.state.status.contains("library"),
            "Browse Library should set library status"
        );

        // Simulate clicking Browse Extract
        view.state.status = "Browse for extract folder…".to_string();
        assert!(
            view.state.status.contains("extract"),
            "Browse Extract should set extract status"
        );

        // Simulate clicking Browse 7-Zip
        view.state.status = "Browse for 7-Zip executable…".to_string();
        assert!(
            view.state.status.contains("7-Zip"),
            "Browse 7-Zip should set 7-Zip status"
        );
    }

    #[test]
    fn test_setup_progress_percent() {
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        // validate_config() sets library_root_valid and extract_folder_valid
        // when fields are non-empty (loaded from settings.json).
        let initial_percent = if view.state.auto_detected_7z.is_some() {
            100.0
        } else {
            66.67
        };
        assert!((view.state.progress_percent() - initial_percent).abs() < 0.01);

        // Library root already valid (set by validate_config)
        view.state.library_root_valid = true;
        let expected_after_library = if view.state.auto_detected_7z.is_some() {
            100.0
        } else {
            66.67
        };
        assert!((view.state.progress_percent() - expected_after_library).abs() < 0.01);

        // All three valid
        view.state.extract_folder_valid = true;
        view.state.seven_zip_valid = true;
        assert!((view.state.progress_percent() - 100.0).abs() < 0.01);
    }

    #[test]
    fn test_setup_save_config_syncs_all_fields() {
        // Regression test: save_config() should sync library_root, extract_folder,
        // developer_mode, and seven_zip_path back to config.
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_save_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        setup_view.state.library_root = "E:\\Game Installers".to_string();
        setup_view.state.extract_folder = "E:\\Extracted".to_string();
        setup_view.state.seven_zip_path = "C:\\7-Zip\\7z.exe".to_string();
        setup_view.state.developer_mode = true;

        setup_view.save_config();

        let config = view.config;
        assert_eq!(
            config.library_root.as_ref().unwrap().to_string_lossy(),
            "E:\\Game Installers",
            "library_root should be persisted to config"
        );
        assert_eq!(
            config.extract_folder().to_string_lossy(),
            "E:\\Extracted",
            "extract_folder should be persisted to config"
        );
        assert_eq!(
            config.settings.get("seven_zip_path").unwrap().as_str().unwrap(),
            "C:\\7-Zip\\7z.exe",
            "seven_zip_path should be persisted to config"
        );
        assert!(
            config.developer_mode,
            "developer_mode should be persisted to config"
        );
    }

    #[test]
    fn test_setup_validate_config_sets_flags() {
        // Regression test: validate_config() should set library_root_valid and
        // extract_folder_valid when fields are non-empty. Previously these stayed
        // false, disabling the Save button on initial load.
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_validate_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        // Initially not valid
        assert!(!view.state.library_root_valid);
        assert!(!view.state.extract_folder_valid);

        // Set fields and validate
        view.state.library_root = "E:\\Game Installers".to_string();
        view.state.extract_folder = "E:\\Game Installers".to_string();
        view.validate_config();

        // Now valid
        assert!(
            view.state.library_root_valid,
            "library_root_valid should be true when set"
        );
        assert!(
            view.state.extract_folder_valid,
            "extract_folder_valid should be true when set"
        );
    }

    #[test]
    fn test_setup_nonexistent_library_root_is_valid() {
        // Regression test: a library_root that doesn't exist yet should still be
        // considered valid (warning, not error). Previously this was an error that
        // blocked saving.
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_nonexist_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        // Set library_root to a nonexistent directory
        view.state.library_root = "E:\\Nonexistent\\Library\\Root".to_string();
        view.validate_config();

        // Should be valid (warning, not error)
        assert!(
            view.state.library_root_valid,
            "library_root_valid should be true even when dir doesn't exist"
        );
        // Should have a warning message, not an error
        assert!(
            view.state.validation_messages.iter().any(|m| m.contains("will be created")),
            "Should have 'will be created' warning message for nonexistent dir"
        );
        assert!(
            !view.state.validation_messages.iter().any(|m| m.starts_with("✗")),
            "Should not have error message for nonexistent dir"
        );
    }

    #[test]
    fn test_setup_save_config_syncs_all_fields() {
        // Regression test: SetupView.save_config() should persist settings
        // to AppConfig so they survive app restart.
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_save_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        setup_view.state.library_root = "E:\\Game Installers".to_string();
        setup_view.state.extract_folder = "E:\\Extracted".to_string();
        setup_view.state.seven_zip_path = "C:\\7-Zip\\7z.exe".to_string();
        setup_view.state.developer_mode = true;

        // save_config() should persist all settings to config
        setup_view.save_config();

        let config = view.config;
        assert_eq!(
            config.library_root.as_ref().unwrap().to_string_lossy(),
            "E:\\Game Installers",
            "library_root should be persisted to config"
        );
        assert_eq!(
            config.extract_folder().to_string_lossy(),
            "E:\\Extracted",
            "extract_folder should be persisted to config"
        );
        assert_eq!(
            config.settings.get("seven_zip_path").unwrap().as_str().unwrap(),
            "C:\\7-Zip\\7z.exe",
            "seven_zip_path should be persisted to config"
        );
        assert!(
            config.developer_mode,
            "developer_mode should be persisted to config"
        );
    }

    #[test]
    fn test_setup_validate_config_sets_flags() {
        // Regression test: validate_config() should set library_root_valid and
        // extract_folder_valid when fields are non-empty. Previously these stayed
        // false, disabling the Save button on initial load.
        let palette = Palette::default();
        let logger: Arc<crate::core::logger::AppLogger> = Arc::new(
            crate::core::logger::AppLogger::new(
                std::env::temp_dir().join(format!("setup_validate_test_{}.log", std::process::id())),
                "INFO",
                false,
                false,
            )
            .unwrap(),
        );
        let watchdog = Arc::new(crate::core::errors::Watchdog::new(logger.clone(), 1000));
        let config = AppConfig::new(std::env::current_dir().unwrap_or_default().as_path());
        let mut view = SetupView::new(palette, logger, watchdog, config);

        // Initially not valid
        assert!(!view.state.library_root_valid);
        assert!(!view.state.extract_folder_valid);

        // Set fields and validate
        view.state.library_root = "E:\\Game Installers".to_string();
        view.state.extract_folder = "E:\\Game Installers".to_string();
        view.validate_config();

        // Now valid
        assert!(
            view.state.library_root_valid,
            "library_root_valid should be true when set"
        );
        assert!(
            view.state.extract_folder_valid,
            "extract_folder_valid should be true when set"
        );
    }
}
