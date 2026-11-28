# UI Design Review — Consolidated TODO List

Compiled from all 6 design review checklist files (Scan, Review, Organize, Artwork, Done, Setup).
Generated from fresh screenshots captured 2026-11-28.

---

## Executive Summary

**Every view is 0/16 content quadrants, 16/16 dead space.** Every quadrant is 97–100% dark. All screenshots show empty states because mock mode creates archive files on disk but never triggers a scan, so view state stays empty.

All OCR button verification PASSES — all buttons the code says should be there ARE visible. The remaining work is purely layout/population: views need actual content so screenshots show populated UI instead of empty states.

---

## Root Cause (applies to all views)

**Mock mode creates archive files on disk but never triggers a scan.**
- `Application::new()` in `src/app/application.rs:50-91` creates mock archives in `library_root` for "populated", "error", and "loading" scenarios
- But no scan is ever run, so `ScanViewState::discovered_archives` stays empty
- `MainWindow::sync_archives()` only copies archives when `discovered_archives` is non-empty
- Result: all downstream views (Review, Organize, Artwork, Done) stay empty

**Fix needed:** In `MainWindow::new()`, when `config.mock_mode` is true and scenario is not "empty", populate `scan_view.state.discovered_archives` from mock archives on disk, then call `sync_archives()` to push to all downstream views.

---

## View-by-View Findings & TODO Items

### SCAN VIEW
**File:** `docs/screenshots/Scan/Scan - Design Review Checklist - CHECKLIST.txt`
**Status:** 0/16 content, 16/16 dead space

| Quadrant | Dark % | Issue | Action |
|----------|--------|-------|--------|
| r1c1 Top-Left | 92.02% | Dead space | Add scan title + description |
| r1c2 Top-Center-Left | 99.72% | Dead space | Add phase indicators |
| r1c3 Top-Center-Right | 99.72% | Dead space | Add progress bar |
| r1c4 Top-Right | 99.72% | Dead space | Add user profile / settings |
| r2c1 Mid-Top-Left | 100.0% | Dead space | Add archive count stat card |
| r2c2 Mid-Top-Center-Left | 99.72% | Dead space | Add discovered archives list |
| r2c3 Mid-Top-Center-Right | 99.54% | Dead space | Add status message |
| r2c4 Mid-Top-Right | 100.0% | Dead space | Add activity feed header |
| r3c1–r4c4 | 100.0% | Dead space | Add buttons in bottom quadrants |

**Layout Issues:**
- Top-right corner empty → Add user profile, help, or settings button
- Bottom-right corner empty → Add status bar, credits, or quick actions

**TODO items:**
- [ ] Populate scan view with mock archives in mock mode
- [ ] Add title "Scan" in top-left quadrant
- [ ] Add "Start Scan" button in bottom quadrants
- [ ] Add "Scan with Artwork" toggle in bottom area
- [ ] Add progress bar showing scan progress
- [ ] Add activity feed on right side
- [ ] Add archive count stat card
- [ ] Add user profile/settings button in top-right corner

---

### REVIEW VIEW
**File:** `docs/screenshots/Review/Review - Design Review Checklist - CHECKLIST.txt`
**Status:** 0/16 content, 16/16 dead space

| Quadrant | Dark % | Issue | Action |
|----------|--------|-------|--------|
| r1c1 Top-Left | 97.54% | Dead space | Add "Game Review" title |
| r1c2–r1c4 | 99.2–99.4% | Dead space | Add filter pills, category badges |
| r2c1 Mid-Top-Left | 90.37% | Dead space | Add archive list header |
| r2c2–r4c4 | 100.0% | Dead space | Add archive rows, action buttons |

**Layout Issues:**
- Top-right corner empty → Add user profile, help, or settings
- Bottom-right corner empty → Add status bar, credits, or quick actions

**TODO items:**
- [ ] Populate review view with mock archives in mock mode
- [ ] Add "Game Review" title in top-left quadrant
- [ ] Add archive list in left column (r2c1–r3c1)
- [ ] Add "Accept & Next", "Skip", "Wrong Match" buttons in bottom-right
- [ ] Add "Continue to Organization" primary button in bottom-right
- [ ] Add filter pills ("New Only", "Artwork") in top area
- [ ] Add archive count stat card

---

### ORGANIZE VIEW
**File:** `docs/screenshots/Organize/Organize - Design Review Checklist - CHECKLIST.txt`
**Status:** 0/16 content, 16/16 dead space

| Quadrant | Dark % | Issue | Action |
|----------|--------|-------|--------|
| r1c1 Top-Left | 95.94% | Dead space | Add "Organize Archives" title |
| r1c2–r1c4 | 98.9–99.2% | Dead space | Add progress info |
| r2c1 Mid-Top-Left | 99.95% | Dead space | Add archive count |
| r2c2–r4c4 | 100.0% | Dead space | Add organize button, results |

**Layout Issues:**
- Top-right corner empty → Add user profile, help, or settings
- Bottom-right corner empty → Add status bar, credits, or quick actions

**TODO items:**
- [ ] Populate organize view with mock archives in mock mode
- [ ] Add "Organize Archives" title in top-left quadrant
- [ ] Add "Start Organize" button in bottom-right quadrant
- [ ] Add progress bar showing organize progress
- [ ] Add converted/skipped/failed stat cards
- [ ] Add archive list with status

---

### ARTWORK VIEW
**File:** `docs/screenshots/Artwork/Artwork - Design Review Checklist - CHECKLIST.txt`
**Status:** 0/16 content, 16/16 dead space

| Quadrant | Dark % | Issue | Action |
|----------|--------|-------|--------|
| r1c1 Top-Left | 95.97% | Dead space | Add "Artwork & Steam Assets" title |
| r1c2–r1c4 | 98.2–98.9% | Dead space | Add stat cards |
| r2c1–r4c4 | 100.0% | Dead space | Add artwork grid, action buttons |

**Layout Issues:**
- Top-right corner empty → Add user profile, help, or settings
- Bottom-right corner empty → Add status bar, credits, or quick actions

**TODO items:**
- [ ] Populate artwork view with mock archives in mock mode
- [ ] Add "Artwork & Steam Assets" title in top-left quadrant
- [ ] Add "Open Folder", "View Artwork" buttons in bottom bar (DONE)
- [ ] Add "Scan Again", "Review", "Re-download Missing" buttons in bottom bar
- [ ] Add artwork grid showing downloaded assets
- [ ] Add total/downloaded/missing stat cards

---

### DONE VIEW
**File:** `docs/screenshots/Done/Done - Design Review Checklist - CHECKLIST.txt`
**Status:** 0/16 content, 16/16 dead space

| Quadrant | Dark % | Issue | Action |
|----------|--------|-------|--------|
| r1c1 Top-Left | 96.02% | Dead space | Add "Organization Complete" title |
| r1c2–r1c4 | 98.6–99.2% | Dead space | Add stat cards |
| r2c1–r4c4 | 100.0% | Dead space | Add results list, action buttons |

**Layout Issues:**
- Top-right corner empty → Add user profile, help, or settings
- Bottom-right corner empty → Add status bar, credits, or quick actions

**TODO items:**
- [ ] Populate done view with mock results in mock mode
- [ ] Add "Organization Complete" title in top-left quadrant
- [ ] Add "Undo Last Run", "Open Library Folder", "Scan Again" buttons in bottom bar
- [ ] Add converted/skipped/failed stat cards
- [ ] Add per-archive results list

---

### SETUP VIEW
**File:** `docs/screenshots/Setup/Setup - Design Review Checklist - CHECKLIST.txt`
**Status:** 0/16 content, 16/16 dead space

| Quadrant | Dark % | Issue | Action |
|----------|--------|-------|--------|
| r1c1–r3c3 | 96.2–99.9% | Dead space | Add form fields, progress bar |
| r3c4 Mid-Bottom-Right | 100.0% | Dead space | Add action buttons |
| r4c1–r4c4 | 100.0% | Dead space | Add footer, status bar |

**Layout Issues:**
- Top-right corner empty → Add user profile, help, or settings
- Bottom-right corner empty → Add status bar, credits, or quick actions

**TODO items:**
- [ ] Populate setup view with mock config in mock mode
- [ ] Add "Setup Wizard" title in top-left quadrant
- [ ] Add Library Root, Extract Folder, 7-Zip Path fields
- [ ] Add progress bar for 4-step wizard
- [ ] Add "Browse Library", "Browse Extract", "Browse 7-Zip" buttons
- [ ] Add Save button (disabled until valid)

---

## Cross-Cutting TODO Items (all views)

- [ ] **Fix mock mode population** — `src/app/application.rs` and `src/ui/main_window.rs`: When mock mode is active and scenario != "empty", populate scan view's `discovered_archives` from mock archives on disk, then call `sync_archives()` to populate all downstream views
- [ ] **Add content to all 16 quadrants** — Every view should have content in r1c1 through r4c4, not clustered in one corner
- [ ] **Fix top-right corner** — Add user profile, help, or settings button in r1c4 of every view
- [ ] **Fix bottom-right corner** — Add status bar, credits, or quick actions in r4c4 of every view
- [ ] **Fix color contrast** — Worst pair is 1.35:1 (Border on panel), needs 4.5:1 for WCAG AA
- [ ] **Add hot corner primary action** — Primary action button should be in bottom-right corner of each view

---

## Files to Modify

| File | Changes |
|------|---------|
| `src/app/application.rs` | Mock mode: after creating archives, trigger scan population |
| `src/ui/main_window.rs` | In `new()`, when mock_mode and not empty, populate `scan_view.state.discovered_archives` and call `sync_archives()` |
| `src/ui/theme.rs` | Fix color contrast (border on panel 1.35:1 → 4.5:1+) |
| `src/tools/capture_screens.rs` | Improve `generate_design_review_checklist` to be more detailed (specific recommendations per view, priority levels, actionable items) |

---

## Definition of Done

- [ ] All 6 views show content (not 100% dark) in screenshots
- [ ] No quadrant >80% dark unless intentional empty state
- [ ] Content distributed across all quadrants, not clustered
- [ ] Buttons in bottom quadrants (r3/r4)
- [ ] Titles in top quadrants (r1/r2)
- [ ] Top-right corner has user profile/help/settings
- [ ] Bottom-right corner has status bar/credits/quick actions
- [ ] Color contrast passes WCAG AA (4.5:1 minimum)
- [ ] All OCR button verification continues to PASS
