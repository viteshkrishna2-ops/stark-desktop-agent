"""Hidden Tk + headless Edge integration. All confirmation responses are test doubles."""
from time import monotonic, sleep
from unittest.mock import patch
import tkinter as tk
import sys

from app import DesktopAssistant, PRACTICE_TASK
from practice_browser import PracticeBrowser


def main():
    root = tk.Tk()
    root.withdraw()
    browser = PracticeBrowser(headless=True)

    def until(predicate, timeout=30):
        deadline = monotonic()+timeout
        while not predicate():
            root.update()
            if monotonic() >= deadline:
                raise AssertionError((ui.status.get(), ui.proposal.get()))
            sleep(.02)

    try:
        with patch.object(sys,"argv",["app.py","--practice"]), \
                patch("app.Desktop") as desktop, \
                patch("practice_browser.PracticeBrowser", return_value=browser), \
                patch.object(DesktopAssistant, "_restore_window"), \
                patch("app.messagebox.askyesno", side_effect=[True,False,True]) as confirm:
            ui = DesktopAssistant(root)
            assert ui.dry_run.get() and ui.task.get("1.0","end").strip() == PRACTICE_TASK
            ui.capture_button.invoke()
            until(lambda: ui.review_ready)
            ui.approve_button.invoke()
            until(lambda: not ui.execution_active)
            assert browser.context is None
            ui.mode.invoke()
            ui.capture_button.invoke()
            until(lambda: ui.review_ready)
            ui.approve_button.invoke()
            until(lambda: ui.review_ready and ui.workflow.index == 1)
            assert ui.scope_button.winfo_manager()
            ui.scope_button.invoke()
            assert ui.grant is None and ui.workflow.index == 1
            ui.scope_button.invoke()
            until(lambda: not ui.execution_active)
            assert ui.workflow.index == 8, ui.status.get()
            assert ui.workflow.browser_state.preview == "Shopping list"
            assert ui.workflow.browser_state.scroll == 0
            assert confirm.call_count == 3 and ui.grant is None
            assert not desktop.return_value.launch.called
            ui.stop_button.invoke()
            assert ui.workflow is None and ui.stop_event.is_set()
            print("PASS dry run, denial, scoped approval, 8 verified steps, Stop")
    finally:
        browser.close()
        root.destroy()


if __name__ == "__main__":
    main()
