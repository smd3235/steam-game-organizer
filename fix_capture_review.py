import sys

with open('tools/capture_screens.py', 'r') as f:
    content = f.read()

# Find the _capture_review function and replace it
old_func_start = 'def _capture_review(app: application.Application, target: Path) -> int:'
start_idx = content.find(old_func_start)
if start_idx == -1:
    print("ERROR: Could not find _capture_review function")
    exit(1)

# Find the end of this function - next def at same indentation level
end_idx = content.find('\n    def _', start_idx + 1)
if end_idx == -1:
    end_idx = len(content)

new_func = '''def _capture_review(app: application.Application, target: Path) -> int:
    """Capture review screen with review view"""
    review_view = app.window.views["review"]

    # Capture the review view directly - it's a CTkFrame inside the main window,
    # so we capture its screen region directly like _capture_extract_progress does.
    x = review_view.winfo_rootx()
    y = review_view.winfo_rooty()
    w = review_view.winfo_width()
    h = dialog.winfo_height() if hasattr(review_view, 'winfo_height') else review_view.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    fname = target.name
    if img is None or img.size[0] < 100 or img.size[1] < 80:
        raise RuntimeError(f"{target.name}: capture is blank or too small ({w}x{h})")
    spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
    if spread < _FLAT_STDDEV:
        raise RuntimeError(
            f"{target.name}: capture is a single flat colour (stddev {spread:.2f}); "
            "the review view may not be visible"
        )
        img.save(target, "PNG", optimize=True)
        size = target.stat().st_size
        if size < _min_png_bytes(w, h):
            raise RuntimeError(f"{target.name}: PNG is only {size} bytes")
        return size'''

content = content[:start_idx] + new_func + content[end_idx:]

with open('tools/capture_screens.py', 'w') as f:
    f.write(content)

print("Successfully patched capture_screens.py")
