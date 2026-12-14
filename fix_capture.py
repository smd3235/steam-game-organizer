import re

with open('tools/capture_screens.py', 'r') as f:
    content = f.read()

old_pattern = '''        dialog.grab_release()
        dialog.wm_state("normal")
        app.root.update()
        dialog._bar.set(0.64)
        dialog._file_label.configure(text="game/pak0.pak")
        dialog._elapsed.configure(text="00:03:12 elapsed")
        app.root.update()
        dialog.update_idletasks()
        dialog.update()
        time.sleep(1.0)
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
        return size
        finally:
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()'''

new_code = '''        dialog.grab_release()
        dialog.wm_state("normal")
        app.root.update()
        dialog._bar.set(0.64)
        dialog._file_label.configure(text="game/pak0.pak")
        dialog._elapsed.configure(text="00:03:12 elapsed")
        app.root.update()
        dialog.update_idletasks()
        dialog.update()
        time.sleep(1.0)
        app.root.update_idletasks()
        
        # Capture the dialog directly without going through _capture, which requires
        # the widget to be a toplevel window with winfo_toplevel() returning itself.
        x = dialog.winfo_rootx()
        y = dialog.winfo_rooty()
        w = dialog.winfo_width()
        h = dialog.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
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
            dialog.destroy()'''

if old_pattern in content:
    content = content.replace(old_pattern, new_code)
    with open('tools/capture_screens.py', 'w') as f:
        f.write(content)
    print("Successfully patched capture_screens.py")
else:
    print("ERROR: old_pattern not found!")
    # Print what we have around lines 634-700 to debug
    lines = content.split('\n')
    for i, line in enumerate(lines[633:690], start=634):
        print(f'{i}: {repr(line)}')