# ui_dummy.py (ModalDummy version)
import os
import uuid
from datetime import datetime

from pyrevit import forms, revit
import handlers


class DummyCopilotWindow(forms.WPFWindow):
    def __init__(self):
        xaml_path = os.path.join(os.path.dirname(__file__), 'DummyWindow.xaml')
        forms.WPFWindow.__init__(self, xaml_path)

        # Revit context
        self.doc = revit.doc
        self.uidoc = revit.uidoc

        # Simple per-window session id
        self.session_id = str(uuid.uuid4())[:8]
        self.SessionLabel.Text = "Session: {}".format(self.session_id)

        self._log("Modal Dummy Copilot started.")

    # --- helpers -------------------------------------------------------------

    def _log(self, msg):
        timestamp = datetime.now().strftime("%H:%M:%S")
        line = "[{} | {}] {}\n".format(self.session_id, timestamp, msg)
        self.OutputBox.AppendText(line)
        self.OutputBox.ScrollToEnd()

    # --- button handlers -----------------------------------------------------

    def OnCountWalls(self, sender, args):
        try:
            n = handlers.count_walls(self.doc)
            self._log("Found {} wall(s) in the current document.".format(n))
        except Exception as ex:
            self._log("Error counting walls: {}".format(ex))

    def OnTagSelectedWalls(self, sender, args):
        count, err = handlers.tag_selected_walls(self.uidoc, self.doc)
        if err:
            self._log(err)
        else:
            self._log('Tagged {} wall(s) with comment "BIM Copilot PoC".'.format(count))

    def OnCloseAndInspect(self, sender, args):
        # Log, then close the modal dialog to return control to Revit
        self._log("Closing window to inspect model in Revit.")
        self.Close()
