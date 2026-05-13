# external_handler.py
from Autodesk.Revit.UI import IExternalEventHandler
from pyrevit import revit
import handlers


class DummyCopilotRevitHandler(IExternalEventHandler):
    def __init__(self):
        # simple request type; you could also use an enum
        self.request_type = None
        self.window = None

    def Execute(self, app):
        """This runs inside a valid Revit API context."""
        try:
            if self.window is None:
                return

            uidoc = app.ActiveUIDocument
            if uidoc is None:
                self.window._log("No active document.")
                return

            doc = uidoc.Document

            if self.request_type == "COUNT_WALLS":
                n = handlers.count_walls(doc)
                self.window._log(
                    "Found {} wall(s) in the current document.".format(n)
                )

            elif self.request_type == "TAG_WALLS":
                count, err = handlers.tag_selected_walls(uidoc, doc)
                if err:
                    self.window._log(err)
                else:
                    self.window._log(
                        'Tagged {} wall(s) with comment "BIM Copilot PoC".'.format(count)
                    )

            else:
                # unknown request; just log it
                self.window._log(
                    "Unknown request_type: {}".format(self.request_type)
                )

        except Exception as ex:
            # Make sure we don't crash Revit; just log the error
            try:
                self.window._log("Error in ExternalEvent handler: {}".format(ex))
            except Exception:
                pass
        finally:
            # Reset request so we don't accidentally repeat it
            self.request_type = None

    def GetName(self):
        return "Modeless Dummy Copilot External Event Handler"
