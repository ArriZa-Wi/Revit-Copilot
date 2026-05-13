# -*- coding: utf-8 -*-
"""
Revit model utility functions for extracting model information.
"""
import time
from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInParameter, BuiltInCategory, Wall, Floor, RoofBase,
    ElementId
)
from config import FT_TO_M, FT2_TO_M2, FT3_TO_M3, MAX_LIST_ITEMS

def _safe_name(doc, elem_id):
    try:
        if elem_id and elem_id != ElementId.InvalidElementId:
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

def _pdouble(elem, bip):
    try:
        p = elem.get_Parameter(bip)
        return p.AsDouble() if p else None
    except:
        return None

def _cap_list(items, cap=MAX_LIST_ITEMS):
    try:
        total = len(items)
        truncated = total > cap
        return items[:cap], total, truncated
    except:
        return items, None, False

def _ft(v):
    return float(v) if v is not None else None

def _m(v):
    return (float(v) * FT_TO_M) if v not in (None, "") else None

def _m2(v):
    return (float(v) * FT2_TO_M2) if v not in (None, "") else None

def _m3(v):
    return (float(v) * FT3_TO_M3) if v not in (None, "") else None

def _rf(x):
    return None if x is None else round(float(x), 4)

def _rm(x):
    return None if x is None else round(float(x), 2)

def _drop_none(d):
    return dict((k, v) for (k, v) in d.items() if v is not None)

def get_model_summary(doc, uiapp=None):
    from Autodesk.Revit.DB import Level
    try:
        from Autodesk.Revit.DB.Architecture import Room
    except:
        Room = None

    walls_raw = list(FilteredElementCollector(doc).OfClass(Wall))
    floors_raw = list(FilteredElementCollector(doc).OfClass(Floor))
    roofs_raw = list(FilteredElementCollector(doc).OfClass(RoofBase))
    doors_raw = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Doors).WhereElementIsNotElementType())
    windows_raw = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Windows).WhereElementIsNotElementType())

    wall_types = floor_types = roof_types = []
    try:
        from Autodesk.Revit.DB import WallType, FloorType, RoofType
        wall_types = [getattr(x, "Name", None) for x in FilteredElementCollector(doc).OfClass(WallType)]
        floor_types = [getattr(x, "Name", None) for x in FilteredElementCollector(doc).OfClass(FloorType)]
        roof_types = [getattr(x, "Name", None) for x in FilteredElementCollector(doc).OfClass(RoofType)]
    except:
        pass
    wall_types = [t for t in wall_types if t]
    floor_types = [t for t in floor_types if t]
    roof_types = [t for t in roof_types if t]

    walls = []
    for w in walls_raw:
        try:
            L = _pdouble(w, BuiltInParameter.CURVE_ELEM_LENGTH)
            H = _pdouble(w, BuiltInParameter.WALL_USER_HEIGHT_PARAM)
            A = _pdouble(w, BuiltInParameter.HOST_AREA_COMPUTED)
            V = _pdouble(w, BuiltInParameter.HOST_VOLUME_COMPUTED)
            base_off = _pdouble(w, BuiltInParameter.WALL_BASE_OFFSET)
            top_off = _pdouble(w, BuiltInParameter.WALL_TOP_OFFSET)
            d = {
                "id": w.Id.IntegerValue,
                "type": _type_name(doc, w),
                "level": _safe_name(doc, getattr(w, "LevelId", None)),
                "length_ft": _rf(_ft(L)), "length_m": _rm(_m(L)),
                "height_ft": _rf(_ft(H)), "height_m": _rm(_m(H)),
                "area_ft2": _rf(_ft(A)), "area_m2": _rm(_m2(A)),
                "volume_ft3": _rf(_ft(V)), "volume_m3": _rm(_m3(V)),
                "base_constraint": _safe_name(doc, w.get_Parameter(BuiltInParameter.WALL_BASE_CONSTRAINT).AsElementId()) if w.get_Parameter(BuiltInParameter.WALL_BASE_CONSTRAINT) else None,
                "top_constraint": _safe_name(doc, w.get_Parameter(BuiltInParameter.WALL_HEIGHT_TYPE).AsElementId()) if w.get_Parameter(BuiltInParameter.WALL_HEIGHT_TYPE) else None,
                "base_offset_ft": _rf(_ft(base_off)), "base_offset_m": _rm(_m(base_off)),
                "top_offset_ft": _rf(_ft(top_off)), "top_offset_m": _rm(_m(top_off))
            }
            walls.append(_drop_none(d))
        except:
            pass

    floors = []
    for f in floors_raw:
        try:
            A = _pdouble(f, BuiltInParameter.HOST_AREA_COMPUTED)
            T = _pdouble(f, BuiltInParameter.FLOOR_ATTR_THICKNESS_PARAM)
            floors.append(_drop_none({
                "id": f.Id.IntegerValue,
                "type": _type_name(doc, f),
                "level": _safe_name(doc, getattr(f, "LevelId", None)),
                "area_ft2": _rf(_ft(A)), "area_m2": _rm(_m2(A)),
                "thickness_ft": _rf(_ft(T)), "thickness_m": _rm(_m(T))
            }))
        except:
            pass

    roofs = []
    for r in roofs_raw:
        try:
            A = _pdouble(r, BuiltInParameter.HOST_AREA_COMPUTED)
            roofs.append(_drop_none({
                "id": r.Id.IntegerValue,
                "type": _type_name(doc, r),
                "level": _safe_name(doc, getattr(r, "LevelId", None)),
                "area_ft2": _rf(_ft(A)), "area_m2": _rm(_m2(A))
            }))
        except:
            pass

    doors = []
    for d0 in doors_raw:
        try:
            W = _pdouble(d0, BuiltInParameter.FAMILY_WIDTH_PARAM)
            H = _pdouble(d0, BuiltInParameter.FAMILY_HEIGHT_PARAM)
            doors.append(_drop_none({
                "id": d0.Id.IntegerValue,
                "family_type": _type_name(doc, d0),
                "level": _safe_name(doc, getattr(d0, "LevelId", None)),
                "host_id": getattr(getattr(d0, "Host", None), "Id", ElementId.InvalidElementId).IntegerValue if getattr(d0, "Host", None) else None,
                "width_ft": _rf(_ft(W)), "width_m": _rm(_m(W)),
                "height_ft": _rf(_ft(H)), "height_m": _rm(_m(H))
            }))
        except:
            pass

    windows = []
    for wdw in windows_raw:
        try:
            W = _pdouble(wdw, BuiltInParameter.FAMILY_WIDTH_PARAM)
            H = _pdouble(wdw, BuiltInParameter.FAMILY_HEIGHT_PARAM)
            SH = _pdouble(wdw, BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM)
            windows.append(_drop_none({
                "id": wdw.Id.IntegerValue,
                "family_type": _type_name(doc, wdw),
                "level": _safe_name(doc, getattr(wdw, "LevelId", None)),
                "host_id": getattr(getattr(wdw, "Host", None), "Id", ElementId.InvalidElementId).IntegerValue if getattr(wdw, "Host", None) else None,
                "width_ft": _rf(_ft(W)), "width_m": _rm(_m(W)),
                "height_ft": _rf(_ft(H)), "height_m": _rm(_m(H)),
                "sill_height_ft": _rf(_ft(SH)), "sill_height_m": _rm(_m(SH))
            }))
        except:
            pass

    rooms = []
    try:
        from Autodesk.Revit.DB.Architecture import Room as _Room
        rooms_raw_iter = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType())
    except:
        rooms_raw_iter = []
    for rm in rooms_raw_iter:
        try:
            area = getattr(rm, "Area", None)
            vol = getattr(rm, "Volume", None)
            placed = True
            try:
                placed = (area is not None) and (area > 0)
            except:
                placed = True
            d = {
                "id": rm.Id.IntegerValue,
                "name": getattr(rm, "Name", None) or None,
                "number": rm.Number if hasattr(rm, "Number") else None,
                "level": _safe_name(doc, getattr(rm, "LevelId", None)),
                "area_ft2": _rf(_ft(area)), "area_m2": _rm(_m2(area)),
                "volume_ft3": _rf(_ft(vol)), "volume_m3": _rm(_m3(vol))
            }
            if placed:
                rooms.append(_drop_none(d))
        except:
            pass

    selection = []
    active_view = {}
    if uiapp and uiapp.ActiveUIDocument:
        try:
            uidoc = uiapp.ActiveUIDocument
            av = uidoc.ActiveView
            elev_ft = getattr(getattr(av, "GenLevel", None), "Elevation", None) if getattr(av, "GenLevel", None) else None
            av_level_name = _safe_name(doc, av.GenLevel.Id) if getattr(av, "GenLevel", None) else None
            active_view = _drop_none({
                "name": getattr(av, "Name", None),
                "type": av.ViewType.ToString() if getattr(av, "ViewType", None) else None,
                "level": av_level_name,
                "level_elev_ft": _rf(_ft(elev_ft)),
                "level_elev_m": _rm(_m(elev_ft))
            })
        except:
            active_view = {}
        try:
            sel_ids = list(uidoc.Selection.GetElementIds())
            for sid in sel_ids[:MAX_LIST_ITEMS]:
                el = doc.GetElement(sid)
                selection.append(_drop_none({
                    "id": sid.IntegerValue,
                    "category": getattr(getattr(el, "Category", None), "Name", None),
                    "type": _type_name(doc, el)
                }))
        except:
            selection = []

    warnings_summary = []
    try:
        warns = doc.GetWarnings()
        by_text = {}
        for w in warns:
            k = w.GetDescriptionText()
            by_text[k] = by_text.get(k, 0) + 1
        for txt, cnt in sorted(by_text.items(), key=lambda kv: kv[1], reverse=True)[:5]:
            warnings_summary.append({"message": txt, "count": cnt})
    except:
        warnings_summary = []

    try:
        from Autodesk.Revit.DB import RevitLinkInstance, ImportInstance
        rvt_links = list(FilteredElementCollector(doc).OfClass(RevitLinkInstance))
        cad_imports = list(FilteredElementCollector(doc).OfClass(ImportInstance))
        links_info = {
            "revit_links_count": len(rvt_links),
            "revit_links_names": [getattr(x, "Name", None) for x in rvt_links if getattr(x, "Name", None)],
            "imported_cad_count": len(cad_imports)
        }
    except:
        links_info = {}

    from Autodesk.Revit.DB import Level
    levels_raw = list(FilteredElementCollector(doc).OfClass(Level))
    level_names = []
    level_details = []
    per_level_counts = {}
    for lv in levels_raw:
        nm = getattr(lv, "Name", None)
        elev_ft = getattr(lv, "Elevation", None)
        level_names.append(nm)
        level_details.append(_drop_none({
            "name": nm,
            "elev_ft": _rf(_ft(elev_ft)),
            "elev_m": _rm(_m(elev_ft))
        }))
        per_level_counts[nm] = {"walls": 0, "floors": 0, "roofs": 0, "doors": 0, "windows": 0, "rooms": 0}

    def _inc(lvname, key):
        if not lvname:
            return
        if lvname not in per_level_counts:
            per_level_counts[lvname] = {"walls": 0, "floors": 0, "roofs": 0, "doors": 0, "windows": 0, "rooms": 0}
        per_level_counts[lvname][key] = per_level_counts[lvname].get(key, 0) + 1

    for it in walls:
        _inc(it.get("level"), "walls")
    for it in floors:
        _inc(it.get("level"), "floors")
    for it in roofs:
        _inc(it.get("level"), "roofs")
    for it in doors:
        _inc(it.get("level"), "doors")
    for it in windows:
        _inc(it.get("level"), "windows")
    for it in rooms:
        _inc(it.get("level"), "rooms")

    walls, walls_total, walls_trunc = _cap_list(walls)
    floors, floors_total, floors_trunc = _cap_list(floors)
    roofs, roofs_total, roofs_trunc = _cap_list(roofs)
    doors, doors_total, doors_trunc = _cap_list(doors)
    windows, windows_total, windows_trunc = _cap_list(windows)
    rooms, rooms_total, rooms_trunc = _cap_list(rooms)
    selection, sel_total, sel_trunc = _cap_list(selection)

    sum_wall_area_m2 = _rm(sum((w.get("area_m2") or 0.0) for w in walls))
    sum_floor_area_m2 = _rm(sum((f.get("area_m2") or 0.0) for f in floors))
    sum_room_area_m2 = _rm(sum((r.get("area_m2") or 0.0) for r in rooms))
    avg_wall_height_m = _rm((sum((w.get("height_m") or 0.0) for w in walls) / float(len(walls))) if walls else None)
    max_wall_length_m = _rm(max((w.get("length_m") or 0.0) for w in walls) if walls else None)

    counts = {
        "walls": len(list(FilteredElementCollector(doc).OfClass(Wall))),
        "floors": len(list(FilteredElementCollector(doc).OfClass(Floor))),
        "roofs": len(list(FilteredElementCollector(doc).OfClass(RoofBase))),
        "doors": len(doors_raw),
        "windows": len(windows_raw),
        "rooms": len(rooms)
    }

    rooms_volume_enabled = None
    try:
        from Autodesk.Revit.DB import AreaVolumeSettings
        rooms_volume_enabled = bool(AreaVolumeSettings.GetAreaVolumeSettings(doc).ComputeVolumes)
    except:
        pass

    meta = {
        "schema_version": "1.1",
        "timestamp": int(time.time()),
        "doc_title": getattr(doc, "Title", None)
    }
    summary = {
        "counts": counts,
        "kpis": _drop_none({
            "total_wall_area_m2": sum_wall_area_m2,
            "total_floor_area_m2": sum_floor_area_m2,
            "total_room_area_m2": sum_room_area_m2,
            "avg_wall_height_m": avg_wall_height_m,
            "max_wall_length_m": max_wall_length_m
        })
    }
    elements = {
        "active_view": active_view,
        "levels": sorted([x for x in level_names if x]),
        "level_details": level_details,
        "per_level_counts": per_level_counts,
        "walls": walls, "walls_total": walls_total, "walls_truncated": walls_trunc,
        "floors": floors, "floors_total": floors_total, "floors_truncated": floors_trunc,
        "roofs": roofs, "roofs_total": roofs_total, "roofs_truncated": roofs_trunc,
        "doors": doors, "doors_total": doors_total, "doors_truncated": doors_trunc,
        "windows": windows, "windows_total": windows_total, "windows_truncated": windows_trunc,
        "rooms": rooms, "rooms_total": rooms_total, "rooms_truncated": rooms_trunc,
        "selection": selection, "selection_total": sel_total, "selection_truncated": sel_trunc
    }
    types = {
        "available_wall_types": wall_types[:MAX_LIST_ITEMS],
        "available_floor_types": floor_types[:MAX_LIST_ITEMS],
        "available_roof_types": roof_types[:MAX_LIST_ITEMS]
    }
    units = {"length": ["m", "ft"], "area": ["m^2", "ft^2"], "volume": ["m^3", "ft^3"]}
    flags = {
        "rooms_volume_enabled": rooms_volume_enabled,
        "warnings_top": warnings_summary,
        "links": links_info,
        "caps": {"per_list_cap": MAX_LIST_ITEMS}
    }
    legacy = {"levels": elements["levels"], "counts": counts}
    out = {"meta": meta, "summary": summary, "elements": elements, "types": types, "units": units, "flags": flags}
    out.update(legacy)
    return out

