# ui_dummy.py
import os
import uuid
from datetime import datetime

from pyrevit import forms
# we do NOT import revit here for API calls; those go in the handler


class DummyCopilotWindow(forms.WPFWindow):
    def __init__(self, ext_event, handler):
        xaml_path = os.path.join(os.path.dirname(__file__), 'DummyWindow.xaml')
        forms.WPFWindow.__init__(self, xaml_path)

        # Save references to ExternalEvent + handler
        self._ext_event = ext_event
        self._handler = handler

        # Simple per-window session id (purely for the log)
        self.session_id = str(uuid.uuid4())[:8]
        self.SessionLabel.Text = "Session: {}".format(self.session_id)

        self._log("Modeless Dummy Copilot started.")

    # --- helpers -------------------------------------------------------------

    def _log(self, msg):
        timestamp = datetime.now().strftime("%H:%M:%S")
        line = "[{} | {}] {}\n".format(self.session_id, timestamp, msg)
        self.OutputBox.AppendText(line)
        self.OutputBox.ScrollToEnd()

    # --- button handlers (NO direct Revit API here) -------------------------

    def OnCountWalls(self, sender, args):
        self._log("Requesting wall count via ExternalEvent...")
        self._handler.request_type = "COUNT_WALLS"
        self._ext_event.Raise()

    def OnTagSelectedWalls(self, sender, args):
        self._log("Requesting tag of selected walls via ExternalEvent...")
        self._handler.request_type = "TAG_WALLS"
        self._ext_event.Raise()
