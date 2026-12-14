import sys

with open('tools/capture_screens.py', 'r') as f:
    content = f.read()

# Find and replace the broken _capture_extract_progress function
old_func_start = 'def _capture_extract_progress(app: application.Application, archive: GameArchive, target: Path) -> int:'
old_func_end = '        return _capture(dialog, target)\n'

start_idx = content.find(old_func_start)
if start_idx == -1:
    print("ERROR: Could not find start of _capture_extract_progress")
    exit(1)

end_idx = content.find('\ndef _show_organize', start_idx)
if end_idx == -1:
    print("ERROR: Could not find end of _capture_extract_progress")
    exit(1)

new_func = '''def _capture_extract_progress(app: application.Application, archive: GameArchive, target: Path) -> int:
    """The extraction progress dialog, held open mid-run.

    `ExtractProgressDialog` starts a real extraction thread in its constructor, which would either
    unpack a real archive or fail instantly. `ExtractService` is patched with a stub whose `extract()`
    blocks on an event that is never set, so the dialog stays in its running state long enough to be
    photographed; the thread is a daemon and dies with the process.
    """
    from ui.extract_result_window import ExtractProgressDialog
    release = threading.Event()

    class _BlockingExtract:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def extract(self, *_args, **_kwargs) -> None:
            # Never released: the dialog only has to stay in its running state, and this is a daemon
            # thread that dies with the process.
            release.wait(120)

    with patch("services.extract_service.ExtractService", _BlockingExtract):
        dialog = ExtractProgressDialog(
            app.root,
            archive.path,
            app.config.extract_folder / archive.display_name,
            app.logger,
        )
        dialog.grab_release()
        dialog.wm_state("normal")
        app.root.update()
        dialog._bar.set(0.64)
        dialog._file_label.configure(text="game/pak0.pak")
        dialog._elapsed.configure(text="00:03:12 elapsed")
        app.root.update()
        dialog.update_idletasks()
        dialog.update()
        time.sleep(0.5)
        app.root.update_idletasks()
        time.sleep(0.2)
        app.root.update_idletasks()

        # Capture the dialog directly without going through _capture, which requires
        # the widget to be a toplevel window with winfo_toplevel() returning itself.
        x = dialog.winfo_rootx()
        y = dialog.winfo_rooty()
        w = dialog.winfo_width()
        h = dialog.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        fname = target.name
        if img is None or img.size[0] < 100 or img.size[1] < 80:
            raise RuntimeError(f"{target.name}: capture is blank or too small ({w}x{h})")
        spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
        if spread < _FLAT_STDDEV:
            raise RuntimeError(
                f"{target.name}: capture is a single flat colour (stddev {spread:.2f}); "
                "the dialog may not be visible"
            )
        img.save(target, "PNG", optimize=True)
        size = target.stat().st_size
        if size < _min_png_bytes(w, h):
            raise RuntimeError(f"{target.name}: PNG is only {size} bytes")
        try:
            return size
        finally:
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()
'''

content = content[:start_idx] + new_func + content[end_idx:]

with open('tools/capture_screens.py', 'w') as f:
    f.write(content)

print("Successfully patched capture_screens.py")
