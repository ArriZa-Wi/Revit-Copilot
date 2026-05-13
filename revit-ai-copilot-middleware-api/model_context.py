# -*- coding: utf-8 -*-
import clr
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInParameter,
    Wall, Floor, RoofBase
)

def _safe_name(doc, elem_id):
    try:
        if elem_id:
            el = doc.GetElement(elem_id)
            return getattr(el, "Name", None)
    except:
        pass
    return None

def _type_name(doc, elem):
    try:
        t = doc.GetElement(elem.GetTypeId())
        p = t.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
        return p.AsString() if p else getattr(t, "Name", None)
    except:
        return None

def _param_double(elem, bip):
    try:
        p = elem.get_Parameter(bip)
        return p.AsDouble() if p else None
    except:
        return None

def walls_summary(doc):
    data = []
    for w in FilteredElementCollector(doc).OfClass(Wall):
        try:
            data.append({
                "type": _type_name(doc, w),
                "level": _safe_name(doc, getattr(w, "LevelId", None)),
                "length_ft": _param_double(w, BuiltInParameter.CURVE_ELEM_LENGTH)
            })
        except:
            pass
    return data

def floors_summary(doc):
    data = []
    for f in FilteredElementCollector(doc).OfClass(Floor):
        try:
            data.append({
                "type": _type_name(doc, f),
                "level": _safe_name(doc, getattr(f, "LevelId", None)),
                "area_ft2": _param_double(f, BuiltInParameter.HOST_AREA_COMPUTED)
            })
        except:
            pass
    return data

def roofs_summary(doc):
    data = []
    for r in FilteredElementCollector(doc).OfClass(RoofBase):
        try:
            data.append({
                "type": _type_name(doc, r),
                "level": _safe_name(doc, getattr(r, "LevelId", None))
            })
        except:
            pass
    return data

def get_model_summary(doc):
    walls  = walls_summary(doc)
    floors = floors_summary(doc)
    roofs  = roofs_summary(doc)
    levels = sorted(list({i["level"] for i in (walls + floors + roofs) if i.get("level")}))
    return {
        "levels": levels,
        "counts": {"walls": len(walls), "floors": len(floors), "roofs": len(roofs)},
        "walls": walls,
        "floors": floors,
        "roofs": roofs
    }
