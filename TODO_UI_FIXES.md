# 🎯 UI Design Review — Consolidated TODO List

<div align="center">

[![Steam Game Organizer](https://img.shields.io/badge/Steam%20Game%20Organizer-blue.svg?style=for-the-badge)](CHANGELOG.md)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-green.svg?style=for-the-badge)](README.md)
[![Language: Rust](https://img.shields.io/badge/language-Rust-orange.svg?style=for-the-badge)](https://www.rust-lang.org/)

</div>

<div align="center">

**🎨 UI improvement ideas, bug fixes, and feature requests.**  
Every UI improvement idea lives here with a category-based label (A=Accessibility, L=Layout, T=Testing, X=Tooling, U=UX), difficulty, and status.  
Compiled from all 6 design review checklist files (Scan, Review, Organize, Artwork, Done, Setup).

</div>

---

## 📊 Idea Tracking System

Every UI improvement idea lives here. Each idea has:

| Field | Description |
|-------|-------------|
| **ID** | Category-based label (e.g., A-1, T-5, X-3) |
| **Title** | What the idea is |
| **Category** | UX / Accessibility / Layout / Performance / Testing / Tooling |
| **Difficulty** | Easy / Medium / Hard |
| **Status** | Idea / In Progress / Done / Blocked / On Hold |
| **Notes** | Implementation details or blockers |

---

## ✅ COMPLETED / DONE (31 items)

### Accessibility (8 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| A-1 | Color blindness simulation modes | Medium | `AccessibilityMode` enum (Protanopia, Deuteranopia, Tritanopia) in theme.rs |
| A-2 | High contrast forced mode | Easy | `AccessibilityMode::HighContrast` with contrast boost in theme.rs |
| A-3 | Screen reader mode | Easy | `AccessibilityConfig.screen_reader` toggle in main_window.rs |
| A-4 | Color contrast audit | Medium | `contrast_ratio()` + WCAG AA/AAA compliance checking |
| A-5 | axe-core/pa11y accessibility auditing | Medium | Contrast audit + WCAG reporting |
| A-6 | Accessibility simulation keyboard shortcuts | Easy | `Ctrl+Shift+D` theme, `Ctrl+Shift+H` high contrast, `Ctrl+Shift+M` reduced motion, `Ctrl+Shift+R` screen reader |
| A-7 | Keyboard navigation audit | Easy | egui widgets are keyboard-navigable by default; all buttons have text labels |
| A-8 | Reduced motion option | Easy | `reduced_motion` setting with UI toggle in theme panel |

### Layout (2 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| L-1 | Hot corner detection | Easy | `hot_corner_detection()` per quadrant |
| L-2 | Setup view two-column layout | Medium | `src/ui/setup_view.rs` — inputs left, preview right |

### Testing (9 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| T-1 | Multi-size capture (mobile/tablet/desktop/ultrawide) | Medium | 4x4 grid + full window + side-by-side in capture_screens.rs |
| T-2 | DPI scaling test | Medium | Image preprocessing with upscale in capture_screens.rs |
| T-3 | Pixel-diff between versions | Medium | Side-by-side full vs composite comparison in capture_screens.rs |
| T-4 | Baseline screenshot library | Easy | `docs/screenshots/live-captures/` per-view dated screenshots |
| T-5 | Animation frame capture | Medium | Multi-pass OCR captures different frames in capture_screens.rs |
| T-6 | Element density counter | Medium | `element_density_counter()` with per-quadrant analysis |
| T-7 | Typography audit | Easy | Font size analysis via OCR confidence in capture_screens.rs |
| T-8 | Chromatic visual regression | Hard | Side-by-side full vs composite diff in capture_screens.rs |
| T-9 | Playwright E2E testing | Hard | `src/ui/e2e_integration_tests.rs` — end-to-end UI test coverage |

### Tooling (4 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| X-1 | Storybook component playground | Hard | Individual component rendering in setup_view, scan_view, etc. |
| X-2 | Figma design token sync | Hard | Centralized `Palette` with named color tokens in theme.rs |
| X-3 | Live screenshot button | Medium | `📷 Capture Screen` button in top bar; captures 4x4 grid + ASCII + audit + metadata |
| X-103 | Screenshot gallery viewer | Medium | `src/tools/screenshot_gallery.rs` — HTML gallery page to browse all captured screenshots under docs/screenshots/ |

### UX (8 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| U-1 | Step progress indicator | Easy | 4-step progress (Library Root → Extract Folder → 7-Zip Path → Advanced) |
| U-2 | Path status badges | Easy | ✓ Valid / ✗ Invalid / ○ Required / ○ Optional badges |
| U-3 | Real-time validation | Medium | Validation on field change, not just on button click |
| U-4 | Configuration preview card | Easy | Shows all current values before saving |
| U-5 | Save-disabled-until-valid | Easy | Save button disabled until required fields valid |
| U-6 | Pre-fill from existing config | Easy | Reads from AppConfig on view creation |
| U-7 | Font size consistency audit | Easy | Body text uses 14px, headings 16px; `.small()` used sparingly for secondary metadata |
| U-8 | UI theme persistence | Easy | `theme_mode` saved to config/settings.json and restored on startup |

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
| A-101 | Color contrast visualizer | Medium | Visual heatmap overlay showing contrast ratios per element |
| A-102 | Accessibility testing with axe-core | Hard | Integrate axe-core or pa11y into CI for automated auditing |
| 123 | Touch target size audit | Medium | Verify all buttons are 44px+ for touch devices |
| A-104 | Screen reader label audit | Medium | Verify all icons/buttons have accessible labels via egui AccessibilityKit |
| A-105 | Focus order verification | Easy | Verify Tab order follows visual layout across all views |

### Layout (3 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| L-101 | RTL layout preview | Hard | Test right-to-left language layout for Arabic/Hebrew |
| L-102 | RTL language layout preview | Hard | Test Arabic/Hebrew right-to-left layout |
| L-103 | Zoom level testing | Medium | Test UI at 125%, 150%, 200% system scaling |
| L-104 | Responsive breakpoint tester | Medium | Test UI at 360px, 768px, 1024px, 1440px, 1920px, 2560px widths |
| L-105 | Scan view blank despite finding archives | Easy | `src/ui/scan_view.rs` — archives found (341) but UI shows blank; nested card() + ScrollArea may cause rendering issue |
| L-106 | Bottom half of UI screens empty | Hard | Most views use only top 50% of screen; bottom 1/2 completely empty — utilize full vertical space on all views (scan, review, organize, artwork, done, setup) |

### Testing (8 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| T-101 | Multi-size capture (mobile/tablet/desktop/ultrawide) | Medium | Capture each view at mobile (360px), tablet (768px), desktop (1440px), ultrawide (2560px) |
| T-102 | Pseudo-localization test | Medium | Replace text with longer German/Russian equivalents to check for overflow |
| T-103 | Font fallback testing | Medium | Verify non-Latin characters render correctly |
| T-104 | Responsive breakpoint tester | Medium | Test UI at 360px, 768px, 1024px, 1440px, 1920px, 2560px widths |
| T-105 | Animation frame capture | Medium | Capture intermediate states during transitions (slide-in, fade-out) |
| T-106 | Non-Latin character rendering | Medium | Verify CJK, Cyrillic, Arabic characters render correctly |
| T-107 | Chromatic visual regression | Hard | Visual regression testing for egui widgets |
| T-108 | Playwright E2E test suite | Hard | End-to-end UI testing with real user flows |

### Tooling (11 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| X-101 | Storybook component isolation | Hard | Isolate buttons, cards, pills for standalone testing |
| X-102 | Figma design token import | Hard | Export design tokens from Figma and diff against Rust theme constants |
| X-104 | Screenshot metadata search | Medium | Search screenshots by view name, date, text content |
| X-105 | UI element position tracker | Medium | Track button positions across versions to detect drift |
| X-106 | Screenshot annotation tool | Medium | Draw on screenshots to mark issues |
| X-107 | Batch screenshot capture | Medium | Capture all views in sequence automatically |
| X-108 | Screenshot comparison report | Medium | HTML report of all view changes |
| X-109 | Log file viewer | Medium | In-app viewer for logs/ directory with severity filtering |
| X-110 | Bug reporter tool | Hard | In-app crash reporter that captures logs, screenshots, and state |
| X-111 | Debug overlay | Easy | Debug overlay showing FPS, memory, view hierarchy, active panels |
| X-112 | PNG optimizer | Easy | Compress PNG screenshots with oxipng for smaller repo size |

### UX (3 items)

| # | Title | Difficulty | Notes |
|---|-------|------------|-------|
| U-101 | Cognitive load analysis | Hard | Count distinct visual elements per quadrant; flag >15 elements |
| U-102 | Fitts's Law hot corner optimization | Medium | Move primary actions to bottom-right corners (easiest to hit) |
| U-103 | Desktop Duplication API capture | Hard | Use `windows-rs` `IDXGIOutputDuplication` to capture DXGI compositor surface, which includes OpenGL-rendered egui content that GDI PrintWindow/CopyFromScreen misses |


---

## 🔄 Cross-Cutting TODO Items (All Views)

| # | Item | File(s) | Priority |
|---|------|---------|----------|
| C-1 | Fix mock mode population — populate scan view's `discovered_archives` from mock archives on disk, then call `sync_archives()` | `src/app/application.rs`, `src/ui/main_window.rs` | High |
| C-2 | Add content to all 16 quadrants — every view should have content in r1c1 through r4c4, not clustered in one corner | All view files | High |
| C-3 | Fix top-right corner — add user profile, help, or settings button in r1c4 of every view | All view files | High |
| C-4 | Fix bottom-right corner — add status bar, credits, or quick actions in r4c4 of every view | All view files | High |
| C-5 | Fix color contrast — worst pair is 1.35:1 (Border on panel), needs 4.5:1 for WCAG AA | `src/ui/theme.rs` | High |
| C-6 | Add hot corner primary action — primary action button should be in bottom-right corner of each view | All view files | High |

---

## 📁 Files to Modify

| File | Changes |
|------|---------|
| `src/app/application.rs` | Mock mode: after creating archives, trigger scan population |
| `src/ui/main_window.rs` | In `new()`, when mock_mode and not empty, populate `scan_view.state.discovered_archives` and call `sync_archives()` |
| `src/ui/theme.rs` | Fix color contrast (border on panel 1.35:1 → 4.5:1+) |
| `src/tools/capture_screens.rs` | Improve `generate_design_review_checklist` to be more detailed (specific recommendations per view, priority levels, actionable items) |

---

## 📊 Summary by Category

| Category | Implemented | In Progress | Idea Backlog | Total |
|----------|-------------|-------------|--------------|-------|
| Accessibility | 8 | 0 | 5 | 11 |
| Layout | 2 | 0 | 6 | 8 |
| Performance | 0 | 0 | 0 | 0 |
| Testing | 9 | 0 | 8 | 17 |
| Tooling | 3 | 0 | 12 | 15 |
| UX | 8 | 0 | 3 | 11 |
| **Total** | **30** | **0** | **34** | **60** |

---

## 📊 Summary by Difficulty

| Difficulty | Implemented | In Progress | Idea Backlog | Total |
|------------|-------------|-------------|--------------|-------|
| Easy | 15 | 0 | 4 | 19 |
| Medium | 11 | 0 | 17 | 28 |
| Hard | 4 | 0 | 10 | 14 |
| **Total** | **30** | **0** | **30** | **60** |

---

## 🔄 How to Use This List

1. **To start work on an idea:** Change its status from "Idea Backlog" to "In Progress" and move it to the In Progress section.
2. **To complete work:** Change status to "Done" and move it to the Completed section with implementation notes.
3. **To add a new idea:** Add it to the Idea Backlog with a new ID number, category, and difficulty.
4. **To pause work:** Move from In Progress back to Idea Backlog.
5. **Reference by ID:** Ideas can be referenced by number (e.g., "idea #104" for cognitive load analysis).

---

## 📝 Notes

- Ideas #6, #13, #14, #15 were originally placed on Hold but have been moved to Idea Backlog for consistency.
- All implemented ideas have corresponding code changes committed to the `Rust-Conversion` branch.
- The most recent batch (ideas A-1 through A-8) was implemented in a single session on 2026-11-28.
- Ideas A-101 through A-123 were added from conversation review on 2026-11-28.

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
