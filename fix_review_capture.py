import sys

with open('tools/capture_screens.py', 'r') as f:
    content = f.read()

# Find and replace the _capture_review function
old_func = '''def _capture_review(app: application.Application, target: Path) -> int:
    """Capture review screen with review view"""
    review_view = app.window.views["review"]
    return _capture(review_view, target)'''

new_func = '''def _capture_review(app: application.Application, target: Path) -> int:
    """Capture review screen with review view"""
    review_view = app.window.views["review"]
    # Capture directly - the review view is a CTkFrame inside the main window,
    # so we capture its screen region directly like _capture_extract_progress does.
    x = review_view.winfo_rootx()
    y = review_view.winfo_rooty()
    w = review_view.winfo_width()
    h = review_view.winfo_height()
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

if old_func in content:
    content = content.replace(old_func, new_func)
    with open('tools/capture_screens.py', 'w') as f:
        f.write(content)
    print("Successfully patched capture_screens.py")
else:
    print("ERROR: old_pattern not found!")
    # Debug: show what we have around the area
    lines = content.split('\n')
    for i, line in enumerate(lines):
        if '_capture_review' in line:
            print(f"Line {i+1}: {line.rstrip()}")
