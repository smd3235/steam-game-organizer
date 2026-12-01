//! UI Issue Tracker — tracks UI layout issues found during screenshot analysis.
//!
//! Issues are stored as JSON in `docs/screenshots/live-captures/ui_issues/`
//! Each issue has:
//!   - id: unique identifier (ISSUE-0001)
//!   - view: which UI view the issue appears in
//!   - screenshot: path to the screenshot PNG showing the issue
//!   - category: off_screen, dead_zone, misalignment, low_contrast, missing_text, etc.
//!   - severity: Error, Warning, Info
//!   - status: Pending, InProgress, Completed
//!   - description: human-readable description
//!   - location: (x, y) pixel coordinates in the screenshot
//!   - created_at: timestamp when issue was first detected
//!   - updated_at: timestamp when status last changed
//!   - resolved_at: timestamp when issue was completed
//!   - notes: optional free-form notes

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

/// Severity level of a UI issue.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub enum Severity {
    Info,
    Warning,
    Error,
}

impl std::fmt::Display for Severity {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Severity::Info => write!(f, "INFO"),
            Severity::Warning => write!(f, "WARN"),
            Severity::Error => write!(f, "ERROR"),
        }
    }
}

/// Status of a UI issue in the fix workflow.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum IssueStatus {
    Pending,
    InProgress,
    Completed,
}

impl std::fmt::Display for IssueStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            IssueStatus::Pending => write!(f, "Pending"),
            IssueStatus::InProgress => write!(f, "In Progress"),
            IssueStatus::Completed => write!(f, "Completed"),
        }
    }
}

/// Category of UI issue detected.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub enum IssueCategory {
    OffScreen,
    DeadZone,
    Misalignment,
    LowContrast,
    MissingText,
    Overlap,
    Spacing,
    Color,
}

impl std::fmt::Display for IssueCategory {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            IssueCategory::OffScreen => write!(f, "Off-Screen Element"),
            IssueCategory::DeadZone => write!(f, "Dead Zone / Empty Space"),
            IssueCategory::Misalignment => write!(f, "Misalignment"),
            IssueCategory::LowContrast => write!(f, "Low Contrast"),
            IssueCategory::MissingText => write!(f, "Missing Text"),
            IssueCategory::Overlap => write!(f, "Element Overlap"),
            IssueCategory::Spacing => write!(f, "Spacing Issue"),
            IssueCategory::Color => write!(f, "Color Issue"),
        }
    }
}

/// A single UI issue tracked in the system.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UiIssue {
    pub id: String,
    pub view: String,
    pub screenshot: String,
    pub category: IssueCategory,
    pub severity: Severity,
    pub status: IssueStatus,
    pub description: String,
    pub location: (u32, u32),
    pub created_at: u64,
    pub updated_at: u64,
    pub resolved_at: Option<u64>,
    pub notes: Option<String>,
}

/// In-memory issue tracker that persists to JSON on disk.
pub struct UiIssueTracker {
    issues: HashMap<String, UiIssue>,
    issues_dir: PathBuf,
    next_id: u32,
}

impl UiIssueTracker {
    /// Create a new tracker, loading existing issues from disk.
    pub fn new(issues_dir: PathBuf) -> Result<Self, String> {
        fs::create_dir_all(&issues_dir)
            .map_err(|e| format!("Failed to create issues dir: {}", e))?;

        let mut issues: HashMap<String, UiIssue> = HashMap::new();
        let mut next_id: u32 = 1;

        if let Ok(entries) = fs::read_dir(&issues_dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.extension().map_or(false, |ext| ext == "json") {
                    if let Ok(content) = fs::read_to_string(&path) {
                        if let Ok(issue) = serde_json::from_str::<UiIssue>(&content) {
                            let id_num: u32 = issue
                                .id
                                .trim_start_matches("ISSUE-")
                                .parse()
                                .unwrap_or(0);
                            if id_num >= next_id {
                                next_id = id_num + 1;
                            }
                            issues.insert(issue.id.clone(), issue);
                        }
                    }
                }
            }
        }

        Ok(Self {
            issues,
            issues_dir,
            next_id,
        })
    }

    /// Add a new issue. Returns the assigned issue ID.
    pub fn add_issue(
        &mut self,
        view: &str,
        screenshot: &str,
        category: IssueCategory,
        severity: Severity,
        description: &str,
        location: (u32, u32),
    ) -> String {
        let id = format!("ISSUE-{:04}", self.next_id);
        self.next_id += 1;

        let now = now_secs();
        let issue = UiIssue {
            id: id.clone(),
            view: view.to_string(),
            screenshot: screenshot.to_string(),
            category,
            severity,
            status: IssueStatus::Pending,
            description: description.to_string(),
            location,
            created_at: now,
            updated_at: now,
            resolved_at: None,
            notes: None,
        };

        self.issues.insert(id.clone(), issue.clone());
        let _ = self.save_issue(&issue);
        id
    }

    /// Mark an issue as completed (or in-progress).
    pub fn set_status(&mut self, id: &str, status: IssueStatus) -> Result<(), String> {
        let issue = self
            .issues
            .get_mut(id)
            .ok_or_else(|| format!("Issue {} not found", id))?;

        issue.status = status;
        issue.updated_at = now_secs();

        if status == IssueStatus::Completed {
            issue.resolved_at = Some(issue.updated_at);
        } else {
            issue.resolved_at = None;
        }

        // Clone to avoid borrow conflict: self is mutably borrowed for issue,
        // save_issue needs &self
        let issue_clone = issue.clone();
        self.save_issue(&issue_clone)?;
        Ok(())
    }

    /// Add or update notes on an issue.
    pub fn add_note(&mut self, id: &str, note: &str) -> Result<(), String> {
        let issue = self
            .issues
            .get_mut(id)
            .ok_or_else(|| format!("Issue {} not found", id))?;
        issue.notes = Some(note.to_string());
        issue.updated_at = now_secs();
        let issue_clone = issue.clone();
        self.save_issue(&issue_clone)?;
        Ok(())
    }

    /// Get all issues, optionally filtered by status.
    pub fn get_issues(&self, status_filter: Option<IssueStatus>) -> Vec<UiIssue> {
        let mut issues: Vec<UiIssue> = self
            .issues
            .values()
            .filter(|i| status_filter.map_or(true, |s| i.status == s))
            .cloned()
            .collect();
        issues.sort_by(|a, b| b.created_at.cmp(&a.created_at));
        issues
    }

    /// Get a single issue by ID.
    pub fn get_issue(&self, id: &str) -> Option<&UiIssue> {
        self.issues.get(id)
    }

    /// Get counts by status.
    pub fn status_counts(&self) -> (usize, usize, usize) {
        let mut pending = 0;
        let mut in_progress = 0;
        let mut completed = 0;
        for issue in self.issues.values() {
            match issue.status {
                IssueStatus::Pending => pending += 1,
                IssueStatus::InProgress => in_progress += 1,
                IssueStatus::Completed => completed += 1,
            }
        }
        (pending, in_progress, completed)
    }

    /// Save a single issue to disk as JSON.
    fn save_issue(&self, issue: &UiIssue) -> Result<(), String> {
        let path = self.issues_dir.join(format!("{}.json", issue.id));
        let json = serde_json::to_string_pretty(issue)
            .map_err(|e| format!("Failed to serialize issue: {}", e))?;
        fs::write(&path, json)
            .map_err(|e| format!("Failed to write issue file: {}", e))?;
        Ok(())
    }

    /// Export all issues to a markdown report.
    pub fn export_markdown(&self) -> String {
        let mut md = String::new();
        let (pending, in_progress, completed) = self.status_counts();

        md.push_str("# UI Issue Tracker Report\n\n");
        md.push_str(&format!(
            "Generated: {}\n\n",
            now_secs()
        ));
        md.push_str("## Summary\n\n");
        md.push_str(&format!(
            "- **Pending:** {}\n- **In Progress:** {}\n- **Completed:** {}\n- **Total:** {}\n\n",
            pending,
            in_progress,
            completed,
            pending + in_progress + completed
        ));

        // Group by view (owned clones)
        let mut by_view: HashMap<String, Vec<UiIssue>> = HashMap::new();
        for issue in self.issues.values() {
            by_view
                .entry(issue.view.clone())
                .or_default()
                .push(issue.clone());
        }

        let mut views: Vec<String> = by_view.keys().cloned().collect();
        views.sort();

        for view in views {
            let issues = by_view.get(&view).unwrap();
            md.push_str(&format!("\n## View: {}\n\n", view));

            let mut pending_issues: Vec<&UiIssue> = issues
                .iter()
                .filter(|i| i.status != IssueStatus::Completed)
                .collect();
            pending_issues.sort_by(|a, b| {
                b.severity
                    .cmp(&a.severity)
                    .then_with(|| a.created_at.cmp(&b.created_at))
            });

            for issue in pending_issues {
                md.push_str(&format!(
                    "- **[{}] {}** — {}\n  - Severity: {}\n  - Screenshot: `{}`\n  - Location: ({}, {})\n  - Created: {}\n",
                    issue.id,
                    issue.description,
                    issue.category,
                    issue.severity,
                    issue.screenshot,
                    issue.location.0,
                    issue.location.1,
                    format_timestamp(issue.created_at)
                ));
                if let Some(note) = &issue.notes {
                    md.push_str(&format!("  - Note: {}\n", note));
                }
                md.push('\n');
            }

            let completed_count = issues
                .iter()
                .filter(|i| i.status == IssueStatus::Completed)
                .count();
            if completed_count > 0 {
                md.push_str(&format!(
                    "- Completed issues: {}\n\n",
                    completed_count
                ));
            }
        }

        md
    }

    /// Export all issues to an HTML report.
    pub fn export_html(&self) -> String {
        let mut html = String::new();
        let (pending, in_progress, completed) = self.status_counts();

        html.push_str("<!DOCTYPE html>\n<html>\n<head>\n");
        html.push_str("<meta charset=\"UTF-8\">\n");
        html.push_str("<title>UI Issue Tracker Report</title>\n");
        html.push_str("<style>\n");
        html.push_str("body { font-family: system-ui, sans-serif; margin: 20px; background: #1a1a1a; color: #eee; }\n");
        html.push_str("h1 { color: #4fc3f7; }\n");
        html.push_str("h2 { color: #81c784; }\n");
        html.push_str(".stats { background: #2a2a2a; padding: 15px; border-radius: 8px; margin-bottom: 20px; }\n");
        html.push_str(".stats-row { display: flex; gap: 20px; flex-wrap: wrap; }\n");
        html.push_str(".stat { font-size: 0.9em; }\n");
        html.push_str(".stat-val { font-size: 1.2em; font-weight: bold; color: #4fc3f7; }\n");
        html.push_str(".issue { background: #2a2a2a; border-radius: 8px; padding: 15px; margin-bottom: 10px; border: 1px solid #333; }\n");
        html.push_str(".issue-header { display: flex; justify-content: space-between; margin-bottom: 8px; }\n");
        html.push_str(".issue-id { font-weight: bold; color: #4fc3f7; }\n");
        html.push_str(".issue-severity { font-weight: bold; }\n");
        html.push_str(".severity-error { color: #ef5350; }\n");
        html.push_str(".severity-warning { color: #ffca28; }\n");
        html.push_str(".severity-info { color: #29b6f6; }\n");
        html.push_str(".issue-category { color: #ffab91; font-size: 0.85em; }\n");
        html.push_str(".issue-meta { font-size: 0.8em; color: #888; margin-top: 6px; }\n");
        html.push_str(".issue-desc { margin: 8px 0; }\n");
        html.push_str(".status-badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.8em; }\n");
        html.push_str(".status-pending { background: #3a3a3a; }\n");
        html.push_str(".status-inprogress { background: #3a5a8a; }\n");
        html.push_str(".status-completed { background: #2e7d32; }\n");
        html.push_str(".view-section { margin-bottom: 30px; }\n");
        html.push_str(".view-title { color: #81c784; border-bottom: 2px solid #3a3a3a; padding-bottom: 5px; }\n");
        html.push_str("</style>\n");
        html.push_str("</head>\n<body>\n");

        html.push_str(&format!("<h1>UI Issue Tracker Report</h1>\n"));

        html.push_str("<div class=\"stats\">\n<div class=\"stats-row\">\n");
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Pending</div></div>\n",
            pending
        ));
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>In Progress</div></div>\n",
            in_progress
        ));
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Completed</div></div>\n",
            completed
        ));
        html.push_str(&format!(
            "<div class=\"stat\"><div class=\"stat-val\">{}</div><div>Total</div></div>\n",
            pending + in_progress + completed
        ));
        html.push_str("</div>\n</div>\n\n");

        // Group by view (owned clones)
        let mut by_view: HashMap<String, Vec<UiIssue>> = HashMap::new();
        for issue in self.issues.values() {
            by_view
                .entry(issue.view.clone())
                .or_default()
                .push(issue.clone());
        }
        let mut views: Vec<String> = by_view.keys().cloned().collect();
        views.sort();

        for view in views {
            let issues = by_view.get(&view).unwrap();
            html.push_str(&format!("<div class=\"view-section\"><h2 class=\"view-title\">{}</h2>\n", view));

            let mut pending_issues: Vec<&UiIssue> = issues
                .iter()
                .filter(|i| i.status != IssueStatus::Completed)
                .collect();
            pending_issues.sort_by(|a, b| {
                b.severity
                    .cmp(&a.severity)
                    .then_with(|| a.created_at.cmp(&b.created_at))
            });

            for issue in pending_issues {
                let sev_class = match issue.severity {
                    Severity::Error => "severity-error",
                    Severity::Warning => "severity-warning",
                    Severity::Info => "severity-info",
                };
                let status_class = match issue.status {
                    IssueStatus::Pending => "status-pending",
                    IssueStatus::InProgress => "status-inprogress",
                    IssueStatus::Completed => "status-completed",
                };
                html.push_str("<div class=\"issue\">\n");
                html.push_str("<div class=\"issue-header\">\n");
                html.push_str(&format!(
                    "<span class=\"issue-id\">[{} {}]</span>\n",
                    issue.id, issue.category
                ));
                html.push_str(&format!(
                    "<span class=\"issue-severity {}\">{}</span>\n",
                    sev_class, issue.severity
                ));
                html.push_str(&format!(
                    "<span class=\"status-badge {}\">{}</span>\n",
                    status_class, issue.status
                ));
                html.push_str("</div>\n");
                html.push_str(&format!(
                    "<div class=\"issue-desc\">{}</div>\n",
                    issue.description
                ));
                html.push_str(&format!(
                    "<div class=\"issue-meta\">\nView: {} | Screenshot: `{}` | Location: ({}, {}) | Created: {}</div>\n",
                    issue.view,
                    issue.screenshot,
                    issue.location.0,
                    issue.location.1,
                    format_timestamp(issue.created_at)
                ));
                if let Some(note) = &issue.notes {
                    html.push_str(&format!(
                        "<div class=\"issue-meta\"><strong>Note:</strong> {}</div>\n",
                        note
                    ));
                }
                html.push_str("</div>\n");
            }

            let completed_count = issues
                .iter()
                .filter(|i| i.status == IssueStatus::Completed)
                .count();
            if completed_count > 0 {
                html.push_str(&format!(
                    "<p><em>Completed issues: {}</em></p>\n</div>\n",
                    completed_count
                ));
            } else {
                html.push_str("</div>\n");
            }
        }

        html.push_str("</body>\n</html>\n");
        html
    }
}

/// Current time in seconds since UNIX epoch.
pub fn now_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

/// Format a timestamp as a human-readable string.
fn format_timestamp(secs: u64) -> String {
    match SystemTime::UNIX_EPOCH.checked_add(std::time::Duration::from_secs(secs)) {
        Some(dt) => format!("{:?}", dt).split('.').next().unwrap_or("").to_string(),
        None => secs.to_string(),
    }
}

/// Default directory for issue tracker JSON files.
pub fn default_issues_dir() -> PathBuf {
    Path::new("docs/screenshots/live-captures/ui_issues").to_path_buf()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_issue_tracker_add_and_get() {
        let dir = PathBuf::from("/tmp/test_ui_issues");
        let _ = fs::remove_dir_all(&dir);
        let mut tracker = UiIssueTracker::new(dir.clone()).unwrap();

        let id = tracker.add_issue(
            "scan",
            "scan.png",
            IssueCategory::OffScreen,
            Severity::Error,
            "Button cut off on right edge",
            (950, 400),
        );

        assert!(id.starts_with("ISSUE-"));
        let issue = tracker.get_issue(&id).unwrap();
        assert_eq!(issue.view, "scan");
        assert_eq!(issue.severity, Severity::Error);
        assert_eq!(issue.status, IssueStatus::Pending);

        tracker.set_status(&id, IssueStatus::InProgress).unwrap();
        let issue = tracker.get_issue(&id).unwrap();
        assert_eq!(issue.status, IssueStatus::InProgress);

        tracker.set_status(&id, IssueStatus::Completed).unwrap();
        let issue = tracker.get_issue(&id).unwrap();
        assert_eq!(issue.status, IssueStatus::Completed);
        assert!(issue.resolved_at.is_some());

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn test_issue_tracker_persistence() {
        let dir = PathBuf::from("/tmp/test_ui_issues_persist");
        let _ = fs::remove_dir_all(&dir);

        {
            let mut tracker = UiIssueTracker::new(dir.clone()).unwrap();
            tracker.add_issue(
                "review",
                "review.png",
                IssueCategory::DeadZone,
                Severity::Warning,
                "Large empty area in center",
                (400, 300),
            );
        }

        // Reload and verify issue persists
        let tracker = UiIssueTracker::new(dir.clone()).unwrap();
        let issues = tracker.get_issues(None);
        assert_eq!(issues.len(), 1);
        assert_eq!(issues[0].view, "review");

        let _ = fs::remove_dir_all(&dir);
    }
}
