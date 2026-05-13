# script.py
from pyrevit import forms
from Autodesk.Revit.UI import ExternalEvent

import ui_dummy
import external_handler


def main():
    try:
        # Create handler and ExternalEvent
        handler = external_handler.DummyCopilotRevitHandler()
        ext_event = ExternalEvent.Create(handler)

        # Create window and hook them together
        win = ui_dummy.DummyCopilotWindow(ext_event, handler)
        handler.window = win

        # Modeless window: Show(), not ShowDialog()
        win.Show()

    except Exception as ex:
        forms.alert("Failed to open Modeless Dummy Copilot:\n\n{}".format(ex),
                    title="Modeless Dummy Copilot")


if __name__ == "__main__":
    main()
