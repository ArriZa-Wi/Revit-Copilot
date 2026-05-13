from pyrevit import forms
import ui_dummy


def main():
    try:
        win = ui_dummy.DummyCopilotWindow()
        win.ShowDialog()   # Modal version
    except Exception as ex:
        forms.alert("Failed to open Modal Dummy Copilot:\n\n{}".format(ex),
                    title="Modal Dummy Copilot")


if __name__ == "__main__":
    main()
