from Autodesk.Revit.DB import (
    FilteredElementCollector,
    BuiltInCategory,
    BuiltInParameter,
    ElementId,
)
from pyrevit import revit


def count_walls(doc):
    collector = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_Walls)
                 .WhereElementIsNotElementType())
    return collector.GetElementCount()


def tag_selected_walls(uidoc, doc, comment_text="BIM Copilot PoC"):
    try:
        sel_ids = list(uidoc.Selection.GetElementIds())
    except Exception as ex:
        return 0, "Could not read selection: {}".format(ex)

    if not sel_ids:
        return 0, "No elements selected."

    walls = []
    wall_cat_id = ElementId(BuiltInCategory.OST_Walls)

    for eid in sel_ids:
        el = doc.GetElement(eid)
        if el is None:
            continue
        cat = el.Category
        if cat is None:
            continue
        if cat.Id == wall_cat_id:
            walls.append(el)

    if not walls:
        return 0, "Selection contains no walls."

    try:
        # Use pyRevit's transaction wrapper: only pass the name
        with revit.Transaction("Dummy Copilot: Tag Selected Walls"):
            count = 0
            for wall in walls:
                param = wall.get_Parameter(
                    BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS
                )
                if param and (not param.IsReadOnly):
                    param.Set(str(comment_text))
                    count += 1
        return count, None

    except Exception as ex:
        return 0, "Error tagging walls: {}".format(ex)
