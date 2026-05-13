# -*- coding: utf-8 -*-
"""
Code execution, repair logic, and runtime helpers.
"""
import re, traceback
from Autodesk.Revit.DB import (
    XYZ, Line, CurveLoop, FilteredElementCollector, BuiltInParameter, BuiltInCategory,
    Wall, Floor, RoofBase, Level, WallType, FloorType, ElementId, Transaction, TransactionGroup
)
from System.Collections.Generic import List as ClrList
from config import BASE_URL, MAX_REPAIR_ATTEMPTS, DEBUG_MAX_TRACE, DIFF_MAX_LINES
from validation import normalize_code, FORBIDDEN
from http_client import post_json, log_event, md5
from model_helpers import _pdouble

# ------------------- DEBUG HELPERS ----------------
def classify_error_text(txt):
    t = txt or ""
    if re.search(r"no public constructors.*Level", t, re.I):
        return "API_Misuse: Level() constructor"
    if re.search(r"Level '.*' not found", t):
        return "Missing Level: create or pick existing"
    if re.search(r"curve argument is not valid for wall creation", t, re.I):
        return "WallCurveInvalid"
    if re.search(r"Transaction.*already has started", t, re.I):
        return "Transaction Misuse: double start"
    if re.search(r"expected ilist\[curve", t, re.I) or re.search(r"got curveloop|got line", t, re.I):
        return "WrongOverload: Floor.Create"
    if re.search(r"expected elementid", t, re.I) and re.search(r"got bool|got boolean", t, re.I):
        return "WrongOverload: ElementId"
    if re.search(r"wall type.*not found|wall\s*type.*none", t, re.I):
        return "Missing WallType"
    if re.search(r"object reference not set|NoneType|is None", t, re.I):
        return "NullReference"
    return "Unhandled"

def short_trace(txt, n=DEBUG_MAX_TRACE):
    return (txt or "")[:n]

def short_diff(a, b, max_lines=DIFF_MAX_LINES):
    try:
        import difflib
        d = list(difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm=""))
        if len(d) > max_lines:
            d = d[:max_lines] + ["... (diff truncated)"]
        return "\n".join(d)
    except:
        return ""

def error_signature(tb_text):
    t = (tb_text or "").strip().lower()
    m = re.findall(r"(exception[:]? .+)$", t, re.M)
    base = m[-1] if m else t.splitlines()[-1] if t else ""
    base = re.sub(r"\s+", " ", base)
    base = re.sub(r"\b\d+\b", "#", base)
    return base[:160]

# ---- Runtime guards/shims ----
class _LevelShim(object):
    def __init__(self, clr_type):
        self._t = clr_type

    def __getattr__(self, name):
        return getattr(self._t, name)

    def __call__(self, *a, **k):
        raise Exception("API Misuse: Do not call Level(); use Level.Create(doc, elevation_ft) or fetch an existing Level.")

def _guarded_level(LevelClrType):
    return _LevelShim(LevelClrType)

class TaskDialogShim(object):
    @staticmethod
    def Show(a, b=None):
        if b is None:
            title, msg = "TaskDialog", a
        else:
            title, msg = a, b
        raise Exception("TaskDialog: {0}: {1}".format(title, msg))

# --- helper functions moved outside of exec_code() ---
def to_ft(m):
    try:
        return float(m) * 3.28084
    except:
        return m

def get_or_create_level(doc, name=None, elev_ft=0.0):
    lvl = None
    try:
        if name:
            for lv in FilteredElementCollector(doc).OfClass(Level):
                if getattr(lv, "Name", None) == name:
                    lvl = lv
                    break
        else:
            arr = list(FilteredElementCollector(doc).OfClass(Level))
            lvl = arr[0] if arr else None
    except:
        lvl = None
    if lvl is None:
        t = Transaction(doc, "Create Level")
        t.Start()
        try:
            lvl = Level.Create(doc, float(elev_ft))
            if name:
                lvl.Name = name
            t.Commit()
        except:
            t.RollBack()
            raise
    return lvl

def get_default_walltype(doc):
    try:
        from Autodesk.Revit.DB import WallType
        wt = FilteredElementCollector(doc).OfClass(WallType).FirstElement()
        if wt:
            return wt
    except:
        pass
    try:
        wt = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Walls).WhereElementIsElementType().FirstElement()
        if wt:
            return wt
    except:
        pass
    try:
        from Autodesk.Revit.DB import WallType
        arr = list(FilteredElementCollector(doc).OfClass(WallType))
        if arr:
            return arr[0]
    except:
        pass
    return None

def plan_line(x0, y0, x1, y1, level):
    z = float(level.Elevation) if hasattr(level, "Elevation") else 0.0
    x0, y0, x1, y1 = float(x0), float(y0), float(x1), float(y1)
    if abs(x0 - x1) < 1e-6 and abs(y0 - y1) < 1e-6:
        x1 += 1.0
    return Line.CreateBound(XYZ(x0, y0, z), XYZ(x1, y1, z))

def make_rect_floor(doc, level, x0, y0, x1, y1, floor_type_name=None):
    z = float(level.Elevation)
    p = [XYZ(x0, y0, z), XYZ(x1, y0, z), XYZ(x1, y1, z), XYZ(x0, y1, z)]
    loop = CurveLoop()
    for i in range(4):
        loop.Append(Line.CreateBound(p[i], p[(i + 1) % 4]))
    ft = None
    try:
        cand = list(FilteredElementCollector(doc).OfClass(FloorType))
        if floor_type_name:
            for t0 in cand:
                if getattr(t0, "Name", "") == floor_type_name:
                    ft = t0
                    break
        if ft is None and cand:
            ft = cand[0]
    except:
        pass
    if ft is None:
        raise Exception("No FloorType available.")
    loops = ClrList[CurveLoop]()
    loops.Add(loop)
    return Floor.Create(doc, loops, ft.Id, level.Id)

# --------------------- EXECUTION ------------------
class _DocWrapper(object):
    """Helper class to bind doc parameter without using nested functions."""
    def __init__(self, doc):
        self.doc = doc
    
    def get_or_create_level(self, name=None, elev_ft=0.0):
        return get_or_create_level(self.doc, name, elev_ft)
    
    def get_default_walltype(self):
        return get_default_walltype(self.doc)
    
    def make_rect_floor(self, level, x0, y0, x1, y1, floor_type_name=None):
        return make_rect_floor(self.doc, level, x0, y0, x1, y1, floor_type_name)

def exec_code(code_text, uiapp, preview=False):
    uidoc = uiapp.ActiveUIDocument
    if uidoc is None or uidoc.Document is None:
        raise Exception("No active document.")
    doc = uidoc.Document

    # Wrapper with helper methods for levels, floor, etc.
    wrapper = _DocWrapper(doc)

    # Namespace available to generated code
    ns = {
        "__revit__": uiapp,
        "uiapp": uiapp,
        "uidoc": uidoc,
        "doc": doc,
        "XYZ": XYZ,
        "Line": Line,
        "CurveLoop": CurveLoop,
        "FilteredElementCollector": FilteredElementCollector,
        "BuiltInParameter": BuiltInParameter,
        "BuiltInCategory": BuiltInCategory,
        "Wall": Wall,
        "Floor": Floor,
        "RoofBase": RoofBase,
        "Level": _guarded_level(Level),
        "WallType": WallType,
        "FloorType": FloorType,
        "ElementId": ElementId,
        "Transaction": Transaction,
        "TaskDialog": TaskDialogShim,
        "to_ft": to_ft,
        "get_or_create_level": wrapper.get_or_create_level,
        "get_default_walltype": wrapper.get_default_walltype,
        "plan_line": plan_line,
        "make_rect_floor": wrapper.make_rect_floor,
    }

    tg = None
    started_group = False

    try:
        # Only start our own TransactionGroup if the document is NOT already
        # in a transaction. If doc.IsModifiable is True, some outer code
        # is already in a transaction and we must not start a group.
        if not doc.IsModifiable:
            tg = TransactionGroup(doc, "Copilot Preview" if preview else "Copilot Apply")
            tg.Start()
            started_group = True

        # The generated code is responsible for starting/committing a Transaction.
        # We just execute it inside the (optional) group.
        exec(code_text, ns, ns)

        # Handle the group we started (if any)
        if started_group and tg is not None:
            if preview:
                tg.RollBack()
            else:
                tg.Assimilate()

    except Exception:
        if started_group and tg is not None:
            try:
                tg.RollBack()
            except Exception:
                pass
        raise

def regenerate_with_hints(user_prompt, context, reason, tb, session_id):
    extra = ("\n\nPrevious attempts failed with: {0}.\nWrite fresh code. Use helpers available at runtime: "
             "get_or_create_level(name, elev_ft), get_default_walltype(), plan_line(x0, y0, x1, y1, level), "
             "make_rect_floor(level, x0, y0, x1, y1), to_ft(m). For walls, baseline must be horizontal.").format(reason)
    payload = {
        "prompt": user_prompt + extra,
        "context": context,
        "lang": "pyrevit",
        "mode": "generate",
        "session_id": session_id
    }
    return post_json(BASE_URL + "/compose-and-generate", payload)

def try_run_with_repairs(ui, prompt_text, code_initial, context, outpane=None, session_id=None, action_id=None):
    from pyrevit import script
    if outpane is None:
        outpane = script.get_output()
    code = normalize_code(code_initial)
    last_code = None
    last_sig = None
    same_error_count = 0
    regenerated_once = False
    for attempt in range(0, MAX_REPAIR_ATTEMPTS + 1):
        try:
            exec_code(code, ui, preview=True)
            outpane.print_md("✅ Preview succeeded on attempt **{0}**".format(attempt + 1))
            log_event(session_id, "preview_ok", {"attempt": attempt + 1, "code_len": len(code), "code_md5": md5(code)})
            break
        except Exception:
            outpane.print_md("ERROR REPAIR ATTEMPT {0} FAILED".format(attempt + 1))
            tb = traceback.format_exc()
            reason = classify_error_text(tb)
            sig = error_signature(tb)
            outpane.print_md("**Attempt {0} failed** — {1}".format(attempt + 1, reason))
            outpane.print_md("```\n{0}\n```".format(short_trace(tb)))
            log_event(session_id, "attempt_failed", {
                "attempt": attempt + 1,
                "reason": reason,
                "sig": sig,
                "trace_snip": short_trace(tb)
            })
            if sig == last_sig:
                same_error_count += 1
            else:
                same_error_count = 1
                last_sig = sig
            if attempt >= MAX_REPAIR_ATTEMPTS:
                raise
            if last_code is not None and code.strip() == last_code.strip():
                outpane.print_md("_Stuck: code unchanged. Forcing regeneration..._")
                regen = regenerate_with_hints(prompt_text, context, reason, tb, session_id)
                code = normalize_code((regen or {}).get("code", "") or code)
                last_code = None
                continue
            if same_error_count >= 3 and not regenerated_once:
                outpane.print_md("_Same error 3 times. Regenerating fresh code..._")
                regen = regenerate_with_hints(prompt_text, context, reason, tb, session_id)
                code = normalize_code((regen or {}).get("code", "") or code)
                last_code = None
                regenerated_once = True
                same_error_count = 0
                continue
            resp = post_json(BASE_URL + "/repair", {
                "code": code,
                "error": tb,
                "action_id": action_id,
                "prompt": prompt_text,
                "context": context,
                "lang": "pyrevit",
                "note": reason + ". Helpers available: get_or_create_level(name, elev_ft), get_default_walltype(), plan_line(x0,y0,x1,y1,level), make_rect_floor(level,x0,y0,x1,y1), to_ft(m).",
                "session_id": session_id
            })
            new_code = normalize_code((resp or {}).get("code", "") or code)
            if last_code is not None:
                d = short_diff(last_code, new_code)
                if d:
                    outpane.print_md("_Diff vs previous:_\n```\n{0}\n```".format(d))
                    log_event(session_id, "diff", {"attempt": attempt + 1, "diff": d})
            last_code = code
            code = new_code
            log_event(session_id, "repaired", {"attempt": attempt + 1, "code_len": len(code), "code_md5": md5(code)})
    exec_code(code, ui, preview=False)
    log_event(session_id, "applied", {"code_len": len(code), "code_md5": md5(code)})
    return code

