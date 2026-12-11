<!-- 2026-12-11: Record image-backed layout findings and source locations so a nonvisual agent can fix verified clipping without chasing normal whitespace or scroll cropping. -->
# Screenshot Layout Review

**Purpose:** Give an agent without visual access a reproducible description of what is visible in the screenshot gallery, how that compares with the intended UI, and where to make or test a fix.

**Evidence reviewed:** All 12 PNGs in [`docs/screenshots/`](docs/screenshots/). The Tk screenshots are about 2560×1369; the HTML catalog is a 1600×1000 browser viewport. The extraction-dialog PNGs are 2560×1417. `docs/screenshots/ocr_report.json` was not present, so this review is based on the images and source rather than a saved OCR report.

## Highest-priority findings

### 1. Done screen results list is effectively collapsed — confirmed content clipping

- **Image:** [`docs/screenshots/done.png`](docs/screenshots/done.png). The summary and facts are visible, but the per-archive results area appears as a thin strip; the individual outcomes are not readable.
- **Source:** [`ui/done_view.py`](ui/done_view.py), lines 92 and 117–118. The view gives row 3 (the facts rail) `weight=1`, but puts the results textbox in row 4, gives it `height=10`, and never gives row 4 any expansion weight. The `show()` method does insert one line per game at lines 140–173, so the data exists; its container is what is too small.
- **Fix direction:** Let row 4 take the flexible space and keep the facts rail at its natural height. Give the results textbox a useful minimum/requested height, while keeping row 5 (actions) visible. Do not remove the results or reduce their text to make the screenshot look cleaner.
- **Regression check:** With several outcomes populated, assert the results textbox has a substantial rendered height and that its content includes the first and last game. Run at both the supported minimum window size and the maximized size.

### 2. Review category screenshot does not show the category list — confirmed capture failure

- **Image:** [`docs/screenshots/review-category.png`](docs/screenshots/review-category.png) shows the Review page, but the category dropdown list is not visible. It also includes native title/taskbar chrome not present in the plain [`review.png`](docs/screenshots/review.png).
- **Source:** [`tools/capture_screens.py`](tools/capture_screens.py), lines 333–381 and 444–473. `_show_review_category()` treats the existence of the Tcl popdown path as proof that the list is open, then returns its rectangle. A ttk popdown path can exist while the popup is not mapped. `_capture()` unions that rectangle with the main-window rectangle and grabs the raw union, without verifying that the popup is viewable or that the resulting bounds are the intended visible window area.
- **Fix direction:** Verify that the popdown is actually mapped/viewable and has non-zero bounds after posting it. Fail the capture with a useful message if it is closed. Confirm the saved image visibly contains the open list; do not rely only on a returned `"open"` state. Capture only the intended visible window and popup bounds, not unrelated taskbar/desktop pixels.
- **Regression check:** Assert the popdown is mapped before capture, then inspect the output image (or verify a distinctive category option with OCR) to prove the list is present. The image should differ from `review.png` specifically by the visible list, not by desktop chrome.

### 3. Batch Extract header can run its destination path off the right edge — confirmed layout risk

- **Image:** [`docs/screenshots/batch-extract.png`](docs/screenshots/batch-extract.png). The count and destination path are packed into the top-right header and the path reaches the window edge, where its ending is clipped.
- **Source:** [`ui/batch_extract_window.py`](ui/batch_extract_window.py), lines 98–121. Header columns 1 and 2 have weight 0; the count and full destination path are on row 0. `header_dest` has no wrap length or width limit. The explanatory label occupies row 1 and spans only columns 0–1.
- **Fix direction:** Keep the title and count in the first row; move the destination to a row with available width, or render a bounded/wrapped path with the full path still accessible (for example, via selection or a tooltip). Preserve the explanatory text and count. Avoid simply shrinking the font until the path happens to fit.
- **Regression check:** Use a long destination path and confirm the header’s visible text does not extend past its container at both 600px minimum width and maximized width.

### 4. Catalog toolbar is forced into one row at the screenshot width — likely cause of crowding

- **Image:** [`docs/screenshots/catalog.png`](docs/screenshots/catalog.png). The toolbar’s search, sort controls, folder fields, and setup action are crowded; some labels/fields appear compressed or collide.
- **Source:** [`services/catalog_service.py`](services/catalog_service.py), toolbar markup at lines 669–700 and styles at lines 1831–1844. `.bar-inner` is a flex row with no wrapping. Wrapping is enabled only in the `max-width:560px` rule at lines 2082–2087. The capture uses a 1600×1000 viewport by default in [`tools/capture_screens.py`](tools/capture_screens.py), lines 526–576 and 775–777, so that narrow-screen rule does not apply.
- **Fix direction:** Check actual element bounds in Edge at 1600px, then introduce an appropriate breakpoint or a deliberate two-row toolbar layout. Group related controls and keep labels associated with their inputs; do not solve the collision by hiding sort options or making the inputs unusably narrow.
- **Regression check:** Render the catalog at 1600×1000 and a narrow viewport. Confirm no toolbar element overlaps another or extends past the viewport, and that keyboard focus still reaches every action.

## Other image observations and how to interpret them

| Screenshot | What the image shows | Interpretation / next step |
|---|---|---|
| [`scan.png`](docs/screenshots/scan.png), [`scan-running.png`](docs/screenshots/scan-running.png) | Main content is concentrated in the upper and lower portions of a maximized window, with a large center area. | No specific clipped control is established by these images. Check the real minimum-size layout before changing the vertical spacing; blank space alone is not proof of offscreen content. |
| [`review.png`](docs/screenshots/review.png) | Review controls and selected-game details are visible. The game queue uses a scrolling canvas. | No proven offscreen detail. Do not treat unused space below the queue as hidden rows; inspect the queue’s scroll region and scrollbar before changing card sizing. |
| [`organize.png`](docs/screenshots/organize.png) | Plan and work content are visible, with a large plan area. | The plan textbox is intentionally flexible (`ui/organize_view.py`, lines 92–105); its empty area is not by itself a clipping defect. Keep the work panel and footer controls visible when adjusting it. |
| [`artwork.png`](docs/screenshots/artwork.png) | The artwork cards are visible in a scrollable panel; unused canvas area remains below them. | The canvas and its content have separate scroll geometry in `ui/artwork_view.py`, lines 45–55. Verify `scrollregion` and the themed canvas background before altering card heights. |
| [`setup.png`](docs/screenshots/setup.png) | Folder fields and Save Setup are visible; the checks/report area expands to fill much of the maximized dialog. | The report area is the weighted row (`ui/setup_window.py`, lines 69–78 and 160–178). The screenshot does not establish that a control is clipped. |
| [`batch-extract.png`](docs/screenshots/batch-extract.png) | Besides the header issue above, the table is a very large white area with only a few rows near its top. | The `ttk.Treeview` is configured in [`ui/batch_extract_window.py`](ui/batch_extract_window.py), lines 125–143, but no matching dark Treeview style is set. [`ui/theme.py`](ui/theme.py) configures CustomTkinter colors rather than ttk styles, and the ttk palette test in [`tests/test_render_integrity.py`](tests/test_render_integrity.py) does not include this dialog. Consider applying the app palette and readable row/heading styles. This is a theme/empty-space issue, not evidence that rows are offscreen. |
| [`extract-progress.png`](docs/screenshots/extract-progress.png) | Progress labels, bar, elapsed time, and Cancel sit near the top of a very large window; the rest is mostly empty. Main-window/taskbar pixels are also visible around the dialog. | The capture maximizes the top-level in [`tools/capture_screens.py`](tools/capture_screens.py), lines 333–381. `ExtractProgressDialog` packs its controls into a natural-height stack ([`ui/extract_result_window.py`](ui/extract_result_window.py), lines 27–120); it does not redistribute content usefully when maximized. Reflow the content for the requested maximized layout, and verify the actual window bounds. |
| [`extract-result.png`](docs/screenshots/extract-result.png) | Result details and buttons are separated by a large amount of empty space; main-window/taskbar pixels appear in the capture. | `ExtractResultWindow` uses a fixed-height placed header and an expanding body/footer ([`ui/extract_result_window.py`](ui/extract_result_window.py), lines 151–242). Make the maximized arrangement intentional and ensure long messages/paths wrap inside the content area. Do not assume `state("zoomed")` alone proves the screenshot covers the usable window. |
| [`catalog.png`](docs/screenshots/catalog.png) | The last visible row of cards is cut by the bottom of the image. | The page is intentionally scrollable and the image is only a 1000px viewport. This is normal viewport cropping, not proof the cards are outside the browser window. If the gallery must show complete cards, capture a taller viewport or scroll to a representative section; do not force the entire library into one screen. |
| [`review-category.png`](docs/screenshots/review-category.png) | See finding 2: no open list is visible, and the image contains desktop/window chrome. | Capture validation failure; fix the capture proof and bounds. |

## Capture and test caveats

- [`tools/capture_screens.py`](tools/capture_screens.py) `_maximize()` checks the Tk state is `"zoomed"` (lines 333–346), but that state check does not establish that the captured rectangle equals the usable monitor work area. `_capture()` grabs the widget rectangle and any extra rectangles (lines 348–381). The extraction images are 2560×1417 while the main-window images are about 2560×1369; the extraction images visibly include taskbar/background pixels. Inspect actual `winfo_root*`/size values and monitor work-area behavior rather than masking this with a crop.
- [`tools/layout_audit.py`](tools/layout_audit.py) audits the five main views, not the extraction or batch dialogs (lines 194–209). Its `walk()` deliberately stops inside scrollable canvases (lines 37–57). A clean result therefore cannot certify the dialogs, HTML catalog, or scrolled content.
- Preserve the user’s requirement that captured Tk windows be maximized unless they explicitly change it. The fix should make content usable in that layout and capture only the visible app surface; do not silently revert the capture script to normal-sized windows.
- OCR is useful for proving expected text exists, but it does not prove that the text is fully visible or that controls do not overlap. Pair it with geometry checks and image inspection.

## Recommended implementation order

1. Fix the Done results row; this is the clearest actual content-clipping defect.
2. Make the category popup capture prove the popup is visible and exclude unrelated desktop bounds.
3. Reflow the Batch Extract header for long paths and apply a dark Treeview style.
4. Fix catalog toolbar wrapping at the actual 1600px viewport; leave the card viewport crop as a capture/scroll choice unless cards are clipped while the browser itself is scrolled to them.
5. Rework the extraction dialogs for a deliberate maximized layout and verify their usable-window bounds.
6. Re-run focused UI geometry checks at the supported minimum and maximized sizes, regenerate the screenshot gallery, then inspect every PNG again. Keep the normal scrollable/empty regions unchanged unless a measurement proves content is unreachable.
