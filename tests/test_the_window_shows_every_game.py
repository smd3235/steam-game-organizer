"""Extracted from tests/test_batch_extract.py.

    TheWindowShowsEveryGame was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication, QWidget, QLabel
from core.logger import AppLogger
from services.batch_extract_service import EXTRACTING
from services.batch_extract_service import BatchExtractJob
from tests.tk_support import close_qapp, sandbox_app


def _labels_pyside(widget):
    """Collect the text of every QLabel inside a widget, recursively."""
    found = []
    for child in widget.findChildren(QLabel):
        found.append(child.text())
    return found


class TheWindowShowsEveryGame(unittest.TestCase):
    """The window is the only place the run is visible, so the things it promises are asserted on the widgets.

    Driven without the job: the queue is filled by hand and the rows rendered, which is what isolates the display
    from the extraction. The run itself is covered by RunningABatchReportsEveryGame.
    """

    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root_dir = Path(temporary.name)
        self.logger = AppLogger(self.root_dir / "x.log")

        self.root = QWidget()
        self.addCleanup(close_qapp, self.root)

    def _plan(self, already_done=0):
        from services.batch_extract_service import BatchItem, BatchPlan

        plan = BatchPlan(destination=self.root_dir / "Out", category="Idle", already_done=already_done)
        for index, name in enumerate(("Alpha", "Beta", "Gamma"), 1):
            plan.items.append(BatchItem(archive=Path(f"C:/library/{name}.zip"), destination=Path(f"C:/out/{name}"), name=name, size=index * 1024 * 1024))
        plan.total_bytes = sum(item.size for item in plan.items)
        return plan

    def _window(self, already_done=0):
        from ui.batch_extract_window import BatchExtractWindow

        self.plan = self._plan(already_done)
        self.window = BatchExtractWindow(self.root, self.plan, self.logger)
        return self.window

    def _text(self):
        # self.list is a QTableWidget: read each row's values and join them.
        lines = []
        for row in range(self.window.list.rowCount()):
            vals = []
            for col in range(self.window.list.columnCount()):
                item = self.window.list.item(row, col)
                vals.append(item.text() if item is not None else "")
            lines.append(" ".join(vals))
        return "\n".join(lines)

    def _labels(self, widget):
        return _labels_pyside(widget)

    def test_every_game_in_the_plan_has_a_row_before_anything_runs(self):
        window = self._window()
        window._render_all()
        self.qapp.processEvents()
        text = self._text()
        for name in ("Alpha", "Beta", "Gamma"):
            self.assertIn(name, text, f"{name} has no row, so there is no way to see its status")
        self.assertEqual(len(window.rows), 3, "a game in the plan has no row to update")

    def test_a_row_shows_the_name_the_size_and_the_status(self):
        window = self._window()
        window._render_all()
        self.qapp.processEvents()
        line = self._text().splitlines()[0]
        self.assertIn("Alpha", line)
        self.assertIn("1 MB", line, f"the row does not show how big the game is: {line!r}")
        self.assertIn("Waiting", line, "a game that has not started does not say so")

    def test_a_row_is_rewritten_in_place_rather_than_reinserted(self):
        """Deleting and reinserting would shift every row below it, so the list would jump under the reader on
        every progress event - a hundred and seventy-six games would be unreadable."""
        window = self._window()
        window._render_all()
        self.qapp.processEvents()
        before_lines = self._text().splitlines()
        item = window.plan.items[1]
        item.state = EXTRACTING
        item.percent = 42
        item.detail = "42%  game/data.bin"
        window._update_row(item)
        self.qapp.processEvents()
        self.assertEqual(len(window.rows), 3, "the row map was rebuilt instead of the rows being updated")
        self.assertEqual(len(self._text().splitlines()), 3, "updating a row changed the number of rows")
        self.assertEqual(self._text().splitlines()[0], before_lines[0], "an earlier row moved")
        self.assertIn("Extracting", self._text().splitlines()[1], "the row did not take its new status")
        self.assertIn("42%", self._text().splitlines()[1], "the row did not take its new detail")

    def test_the_header_states_the_count_and_the_destination(self):
        window = self._window()
        text = " ".join(self._labels(window))
        self.assertIn("Extracting 3 games", text)
        self.assertIn(str(window.plan.destination), text)

    def test_a_long_destination_stays_inside_the_minimum_width_header(self):
        window = self._window()
        window.plan.destination = Path("C:/") / ("Games-" * 12) / "Extracted"
        window.header_dest.setText(str(window.plan.destination))
        self.qapp.processEvents()
        # A long path must gain height through wrapping instead of expanding past the header width.
        self.assertLessEqual(window.header_dest.sizeHint().width(), 540)
        self.assertGreater(window.header_dest.sizeHint().height(), 20, "the long destination was not wrapped")

    def test_the_header_says_how_many_were_left_alone(self):
        """A user who clicks Extract All on 176 games and watches 12 run has to know the other 164 were left
        alone on purpose, or the button looks broken."""
        window = self._window(already_done=164)
        self.qapp.processEvents()
        self.assertIn("164 already unpacked", " ".join(self._labels(window)))

    def test_the_metrics_carry_the_numbers_a_long_run_needs(self):
        """Done, remaining, bytes unpacked, elapsed, throughput and free space. The last is the one that turns a
        healthy run into a failing one, and a batch is the run that can fill a disk."""
        window = self._window()
        window._render_all()
        job = BatchExtractJob(window.plan, self.logger)
        job.started_at = time.monotonic() - 30
        job.written = 50 * 1024 * 1024
        window.job = job
        window._refresh_metrics()
        self.qapp.processEvents()
        metrics = window.metrics.text()
        self.assertIn("unpacked", metrics)
        self.assertIn("free on the drive", metrics)
        self.assertIn("/s", metrics, "no throughput is reported")
        self.assertIn("3 remaining", window.remaining.text())

    def test_the_stop_button_asks_the_job_to_stop_and_says_so(self):
        window = self._window()
        job = BatchExtractJob(window.plan, self.logger)
        window.job = job
        window._stop()
        self.qapp.processEvents()
        self.assertTrue(job.cancel_requested, "the Stop button did not reach the job")
        self.assertIn("STOPPING", window.cancel_btn.text())
        self.assertFalse(window.cancel_btn.isEnabled(), "the Stop button stayed live while stopping, so it could be pressed twice")

    def test_closing_mid_run_cancels_first_rather_than_leaving_the_tool_writing(self):
        window = self._window()
        job = BatchExtractJob(window.plan, self.logger)
        window.job = job
        window._on_close()
        self.qapp.processEvents()
        self.assertTrue(job.cancel_requested, "closing the window left a run going with no window to stop it")

    def test_a_finished_run_names_the_games_that_failed(self):
        """A run of 176 with three failures is a success with caveats, and the caveats should not require
        scrolling through a hundred rows to find."""
        from services.batch_extract_service import FAILED as STATE_FAILED

        window = self._window()
        job = BatchExtractJob(window.plan, self.logger)
        window.job = job
        window.plan.items[1].state = STATE_FAILED
        window.plan.items[1].detail = "Extraction failed (exit 2)"
        job.failed = 1
        job.succeeded = 2
        window._finish()
        self.qapp.processEvents()
        summary = window.summary.text()
        self.assertIn("Failed: Beta", summary)
        self.assertIn("2 extracted", summary)
