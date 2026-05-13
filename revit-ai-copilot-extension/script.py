# -*- coding: utf-8 -*-
"""
BIM Copilot - Main entry point.
This script imports all modules and launches the main UI window.
"""
import clr
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('System')

from Autodesk.Revit.UI import ExternalEvent

# Import all modules
# Note: Most functions are imported by the modules that use them internally.
# We only need to import the main UI class here.
from ui_main import CopilotWindow
from external_handler import CopilotExternalHandler
from pyrevit import forms

# ---------- entry ----------
try:
    # Create one shared handler and ExternalEvent instance
    handler = CopilotExternalHandler(__revit__)
    ext_event = ExternalEvent.Create(handler)

    # Pass handler and ExternalEvent into the main window, and show it modelessly
    CopilotWindow(__revit__, handler, ext_event).Show()
except Exception as ex:
    forms.alert("Copilot failed to open:\n\n{0}".format(ex), title="BIM Copilot")
