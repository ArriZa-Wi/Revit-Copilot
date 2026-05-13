# script.py
from pyrevit import forms
import ui_dummy  # plain import, no leading dot


def main():
    try:
        win = ui_dummy.DummyCopilotWindow()
        win.ShowDialog()   # Modal version (baseline)
    except Exception as ex:
        forms.alert("Failed to open Dummy Copilot:\n\n{}".format(ex),
                    title="Dummy Copilot")


if __name__ == "__main__":
    main()
