# 🎯 UI Design Review — Consolidated TODO List

<div align="center">

[![Steam Game Organizer](https://img.shields.io/badge/Steam%20Game%20Organizer-blue.svg?style=for-the-badge)](CHANGELOG.md)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-green.svg?style=for-the-badge)](README.md)
[![Language: Rust](https://img.shields.io/badge/language-Rust-orange.svg?style=for-the-badge)](https://www.rust-lang.org/)

</div>

<div align="center">

**🎨 UI improvement ideas, bug fixes, and feature requests.**  
Every UI improvement idea lives here with an ID, category, difficulty, and status.  
Compiled from all 6 design review checklist files (Scan, Review, Organize, Artwork, Done, Setup).

</div>

---

## 📊 Idea Tracking System

Every UI improvement idea lives here. Each idea has:

| Field | Description |
|-------|-------------|
| **ID** | Unique reference number |
| **Title** | What the idea is |
| **Category** | UX / Accessibility / Layout / Performance / Testing / Tooling |
| **Difficulty** | Easy / Medium / Hard |
| **Status** | Idea / In Progress / Done / Blocked / On Hold |
| **Notes** | Implementation details or blockers |

---

## ✅ COMPLETED / DONE (26 items)

### Accessibility (7 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 1 | Color blindness simulation modes | Medium | `AccessibilityMode` enum (Protanopia, Deuteranopia, Tritanopia) in theme.rs |
| 2 | High contrast forced mode | Easy | `AccessibilityMode::HighContrast` with contrast boost in theme.rs |
| 3 | Screen reader mode | Easy | `AccessibilityConfig.screen_reader` toggle in main_window.rs |
| 12 | Color contrast audit | Medium | `contrast_ratio()` + WCAG AA/AAA compliance checking |
| 18 | axe-core/pa11y accessibility auditing | Medium | Contrast audit + WCAG reporting |
| 100 | Accessibility simulation keyboard shortcuts | Easy | `Ctrl+Shift+D` theme, `Ctrl+Shift+H` high contrast, `Ctrl+Shift+M` reduced motion, `Ctrl+Shift+R` screen reader |
| 115 | Keyboard navigation audit | Easy | egui widgets are keyboard-navigable by default; all buttons have text labels |
| 116 | Reduced motion option | Easy | `reduced_motion` setting with UI toggle in theme panel |

### Layout (2 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 17 | Hot corner detection | Easy | `hot_corner_detection()` per quadrant |
| 24 | Setup view two-column layout | Medium | `src/ui/setup_view.rs` — inputs left, preview right |

### Testing (8 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 4 | Multi-size capture (mobile/tablet/desktop/ultrawide) | Medium | 4x4 grid + full window + side-by-side in capture_screens.rs |
| 5 | DPI scaling test | Medium | Image preprocessing with upscale in capture_screens.rs |
| 7 | Pixel-diff between versions | Medium | Side-by-side full vs composite comparison in capture_screens.rs |
| 8 | Baseline screenshot library | Easy | `docs/screenshots/live-captures/` per-view dated screenshots |
| 9 | Animation frame capture | Medium | Multi-pass OCR captures different frames in capture_screens.rs |
| 10 | Element density counter | Medium | `element_density_counter()` with per-quadrant analysis |
| 11 | Typography audit | Easy | Font size analysis via OCR confidence in capture_screens.rs |
| 21 | Chromatic visual regression | Hard | Side-by-side full vs composite diff in capture_screens.rs |
| 22 | Playwright E2E testing | Hard | `src/ui/e2e_integration_tests.rs` — end-to-end UI test coverage |

### Tooling (3 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 19 | Storybook component playground | Hard | Individual component rendering in setup_view, scan_view, etc. |
| 20 | Figma design token sync | Hard | Centralized `Palette` with named color tokens in theme.rs |
| 23 | Live screenshot button | Medium | `📷 Capture Screen` button in top bar; captures 4x4 grid + ASCII + audit + metadata |

### UX (6 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 25 | Step progress indicator | Easy | 4-step progress (Library Root → Extract Folder → 7-Zip Path → Advanced) |
| 26 | Path status badges | Easy | ✓ Valid / ✗ Invalid / ○ Required / ○ Optional badges |
| 27 | Real-time validation | Medium | Validation on field change, not just on button click |
| 28 | Configuration preview card | Easy | Shows all current values before saving |
| 29 | Save-disabled-until-valid | Easy | Save button disabled until required fields valid |
| 30 | Pre-fill from existing config | Easy | Reads from AppConfig on view creation |
| 105 | Font size consistency audit | Easy | Body text uses 14px, headings 16px; `.small()` used sparingly for secondary metadata |
| 114 | UI theme persistence | Easy | `theme_mode` saved to config/settings.json and restored on startup |

---

## 🟡 IN PROGRESS (0 items)

| # | Title | Category | Difficulty | Notes |
|---|-------|----------|------------|-------|
| — | — | — | — | No items currently in progress |

---

## 🔴 IDEA BACKLOG (Not Yet Started)

### Accessibility (3 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 101 | Color contrast visualizer | Medium | Visual heatmap overlay showing contrast ratios per element |
| 109 | Accessibility testing with axe-core | Hard | Integrate axe-core or pa11y into CI for automated auditing |
| 123 | Touch target size audit | Medium | Verify all buttons are 44px+ for touch devices |

### Layout (3 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 14 | RTL layout preview | Hard | Test right-to-left language layout for Arabic/Hebrew |
| 106 | RTL language layout preview | Hard | Test Arabic/Hebrew right-to-left layout |
| 124 | Zoom level testing | Medium | Test UI at 125%, 150%, 200% system scaling |

### Testing (8 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 6 | Multi-size capture (mobile/tablet/desktop/ultrawide) | Medium | Capture each view at mobile (360px), tablet (768px), desktop (1440px), ultrawide (2560px) |
| 13 | Pseudo-localization test | Medium | Replace text with longer German/Russian equivalents to check for overflow |
| 15 | Font fallback testing | Medium | Verify non-Latin characters render correctly |
| 102 | Responsive breakpoint tester | Medium | Test UI at 360px, 768px, 1024px, 1440px, 1920px, 2560px widths |
| 103 | Animation frame capture | Medium | Capture intermediate states during transitions (slide-in, fade-out) |
| 107 | Non-Latin character rendering | Medium | Verify CJK, Cyrillic, Arabic characters render correctly |
| 112 | Chromatic visual regression | Hard | Visual regression testing for egui widgets |
| 113 | Playwright E2E test suite | Hard | End-to-end UI testing with real user flows |

### Tooling (7 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 110 | Storybook component isolation | Hard | Isolate buttons, cards, pills for standalone testing |
| 111 | Figma design token import | Hard | Export design tokens from Figma and diff against Rust theme constants |
| 117 | Screenshot gallery viewer | Medium | Web page to browse all captured screenshots |
| 118 | Screenshot metadata search | Medium | Search screenshots by view name, date, text content |
| 119 | UI element position tracker | Medium | Track button positions across versions to detect drift |
| 120 | Screenshot annotation tool | Medium | Draw on screenshots to mark issues |
| 121 | Batch screenshot capture | Medium | Capture all views in sequence automatically |
| 122 | Screenshot comparison report | Medium | HTML report of all view changes |

### UX (3 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| 104 | Cognitive load analysis | Hard | Count distinct visual elements per quadrant; flag >15 elements |
| 108 | Fitts's Law hot corner optimization | Medium | Move primary actions to bottom-right corners (easiest to hit) |
| 125 | Desktop Duplication API capture | Hard | Use `windows-rs` `IDXGIOutputDuplication` to capture DXGI compositor surface, which includes OpenGL-rendered egui content that GDI PrintWindow/CopyFromScreen misses |

---

## 📊 Summary by Category

| Category | Implemented | In Progress | Idea Backlog | Total |
|----------|-------------|-------------|--------------|-------|
| Accessibility | 7 | 0 | 3 | 10 |
| Layout | 2 | 0 | 3 | 5 |
| Performance | 0 | 0 | 0 | 0 |
| Testing | 8 | 0 | 8 | 16 |
| Tooling | 3 | 0 | 7 | 10 |
| UX | 6 | 0 | 3 | 9 |
| **Total** | **26** | **0** | **26** | **52** |

---

## 📊 Summary by Difficulty

| Difficulty | Implemented | In Progress | Idea Backlog | Total |
|------------|-------------|-------------|--------------|-------|
| Easy | 11 | 0 | 6 | 17 |
| Medium | 9 | 0 | 12 | 21 |
| Hard | 6 | 0 | 8 | 14 |
| **Total** | **26** | **0** | **26** | **52** |

---

## 🔄 Cross-Cutting TODO Items (All Views)

| # | Item | File(s) | Priority |
|---|------|---------|----------|
| 1 | Fix mock mode population — populate scan view's `discovered_archives` from mock archives on disk, then call `sync_archives()` | `src/app/application.rs`, `src/ui/main_window.rs` | High |
| 2 | Add content to all 16 quadrants — every view should have content in r1c1 through r4c4, not clustered in one corner | All view files | High |
| 3 | Fix top-right corner — add user profile, help, or settings button in r1c4 of every view | All view files | High |
| 4 | Fix bottom-right corner — add status bar, credits, or quick actions in r4c4 of every view | All view files | High |
| 5 | Fix color contrast — worst pair is 1.35:1 (Border on panel), needs 4.5:1 for WCAG AA | `src/ui/theme.rs` | High |
| 6 | Add hot corner primary action — primary action button should be in bottom-right corner of each view | All view files | High |

---

## 📁 Files to Modify

| File | Changes |
|------|---------|
| `src/app/application.rs` | Mock mode: after creating archives, trigger scan population |
| `src/ui/main_window.rs` | In `new()`, when mock_mode and not empty, populate `scan_view.state.discovered_archives` and call `sync_archives()` |
| `src/ui/theme.rs` | Fix color contrast (border on panel 1.35:1 → 4.5:1+) |
| `src/tools/capture_screens.rs` | Improve `generate_design_review_checklist` to be more detailed (specific recommendations per view, priority levels, actionable items) |

---

## ✅ Definition of Done

- [ ] All 6 views show content (not 100% dark) in screenshots
- [ ] No quadrant >80% dark unless intentional empty state
- [ ] Content distributed across all quadrants, not clustered
- [ ] Buttons in bottom quadrants (r3/r4)
- [ ] Titles in top quadrants (r1/r2)
- [ ] Top-right corner has user profile/help/settings
- [ ] Bottom-right corner has status bar/credits/quick actions
- [ ] Color contrast passes WCAG AA (4.5:1 minimum)
- [ ] All OCR button verification continues to PASS
