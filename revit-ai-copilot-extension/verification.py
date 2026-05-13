# -*- coding: utf-8 -*-
"""
Verification and pipeline functions for code execution.
"""
import re, json
from Autodesk.Revit.DB import FilteredElementCollector, Wall, Floor, RoofBase, BuiltInParameter, BuiltInCategory
from config import BASE_URL
from http_client import post_json, log_event, new_session_id, global_log_event
from validation import normalize_code, validate_code
from execution import try_run_with_repairs
from model_helpers import get_model_summary, _pdouble

# ----------- verification -----------
CREATE_HINTS = [
    r"\bWall\.Create\(", r"\bFloor\.Create\(", r"\bRoof", r"\bFamilyInstance\.", 
    r"\bElementTransformUtils\.", r"\bdoc\.Create\."
]

def model_counts(doc):
    # Helper to count by class
    def _count_class(cls):
        return FilteredElementCollector(doc).OfClass(cls).GetElementCount()

    # Helper to count by category (instance elements only)
    def _count_cat(bic):
        return FilteredElementCollector(doc) \
            .OfCategory(bic) \
            .WhereElementIsNotElementType() \
            .GetElementCount()

    return {
        "walls":   _count_class(Wall),
        "floors":  _count_class(Floor),
        "roofs":   _count_class(RoofBase),
        "doors":   _count_cat(BuiltInCategory.OST_Doors),
        "windows": _count_cat(BuiltInCategory.OST_Windows),
        "rooms":   _count_cat(BuiltInCategory.OST_Rooms),
        "all":     FilteredElementCollector(doc).WhereElementIsNotElementType().GetElementCount()
    }

def looks_like_creator(code_text):
    return any(re.search(p, code_text) for p in CREATE_HINTS)

def infer_targets_from_prompt(text):
    """
    Infer target element types from a user prompt using keyword matching.
    Returns a set of keys such as:
        {"walls", "floors", "roofs", "doors", "windows", "rooms"}.

    - Uses word boundaries to avoid false matches.
    - Detects negations ("don't create", "remove", "delete").
    - If negation is detected, returns empty set.
    """
    t = (text or "").lower()
    keys = set()

    # Negation detection
    negation_patterns = [
        r"\bdon'?t\s+(?:create|add|place|make)",
        r"\bremove\b",
        r"\bdelete\b",
        r"\bno\s+(?:wall|walls|floor|floors|roof|roofs|door|doors|window|windows|room|rooms)\b"
    ]
    has_negation = any(re.search(p, t) for p in negation_patterns)
    if has_negation:
        return keys  # no inference if negation present

    # Keyword → category mapping
    matchers = {
        "walls":   r"\bwall\b",
        "floors":  r"\bfloor\b",
        "roofs":   r"\broof\b",
        "doors":   r"\bdoor\b",
        "windows": r"\bwindow\b",
        "rooms":   r"\broom\b"
    }

    # Add matches
    for key, pattern in matchers.items():
        if re.search(pattern, t):
            keys.add(key)

    return keys

def _expected_length_ft_from_prompt(text):
    t = (text or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(m|meter|meters|ft|feet|foot)", t)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    return (val * 3.28084) if unit.startswith('m') else val

def _any_floor_area_positive(doc):
    try:
        arr = list(FilteredElementCollector(doc).OfClass(Floor))
        for f in arr:
            a = _pdouble(f, BuiltInParameter.HOST_AREA_COMPUTED)
            if a and a > 0.01:
                return True
    except:
        pass
    return False

def _has_wall_near_length(doc, target_len_ft, tol_ratio=0.10):
    if not target_len_ft:
        return True
    try:
        arr = list(FilteredElementCollector(doc).OfClass(Wall))
        lo = target_len_ft * (1.0 - tol_ratio)
        hi = target_len_ft * (1.0 + tol_ratio)
        for w in arr:
            L = _pdouble(w, BuiltInParameter.CURVE_ELEM_LENGTH)
            if L and lo <= L <= hi:
                return True
    except:
        pass
    return False

def run_full_pipeline(uiapp, user_prompt, outpane, session_id, username=None, customer_id=None, machine_name=None, env_metadata=None):
    uidoc = uiapp.ActiveUIDocument
    if uidoc is None or uidoc.Document is None:
        raise Exception("No active document.")
    doc = uidoc.Document

    # session_id = new_session_id()
    outpane.print_md("Session ID: " + str(session_id))

    # Infer targets from the prompt (fallback to empty set if None)
    target_keys = infer_targets_from_prompt(user_prompt) or set()

    outpane.print_md("TARGET KEYS: " + str(target_keys))
    outpane.print_md("DOCS: " + str(doc))

    # Baseline counts before any changes
    before = model_counts(doc)
    outpane.print_md("BEFORE: " + str(before))
    outpane.print_md("**Baseline counts**: " + json.dumps(before))

    # Gather model context
    context = get_model_summary(doc, uiapp)

    log_event(session_id, "start", {
        "prompt": user_prompt,
        "context_levels": context.get("levels", []),
        "counts_before": before,
        "targets": list(target_keys)
    })

    # Expected length (for walls) extracted from the prompt if applicable
    exp_len_ft = _expected_length_ft_from_prompt(user_prompt)

    # Build payload for backend code generation
    payload = {
        "username": username,
        "customer_id": customer_id,
        "machine_name": machine_name,
        "environment_metadata": env_metadata,
        "prompt": user_prompt,
        "context": context,
        "lang": "pyrevit",
        "mode": "generate",
        "session_id": session_id,
        "target_keys": list(target_keys) if target_keys else [],
        # Optional: extra hints for the LLM side (safe to ignore on backend if unused)
        "constraints": {
            "must_use_transactions": True,
            "max_lines": 200,
        },
        "expected_outcome": {
            "targets": list(target_keys) if target_keys else [],
            "checks": {
                "counts_should_increase": True,
                "expected_wall_length_ft": exp_len_ft,
            },
        },
    }

    outpane.print_md("**Generating code…**")

    action_id = str("")

    # Call backend to compose + generate code
    try:
        gen = post_json(BASE_URL + "/compose-and-generate", payload) or {}
        action_id = (gen.get("action_id", "") or "").strip()
    except Exception as e:
        outpane.print_md("⚠️ **Backend error while generating code**:\n```\n{0}\n```".format(str(e)))
        global_log_event(session_id, action_id, {
            "stage": "compose-and-generate",
            "type": "backend_error",
            "error": str(e)
        })
        raise

    code = (gen.get("code", "") or "").strip()
    plan = (gen.get("plan", "") or "").strip()

    outpane.print_md("action_id:::::::::::" + action_id)

    if plan:
        outpane.print_md("**Plan:**\n" + plan)

    # ---------- Static validation BEFORE first run ----------
    issues = validate_code(code)
    if issues:
        outpane.print_md("**Initial validation issues**:\n- " + "\n- ".join(issues))
        outpane.print_md("**CODE (pre-repair):**\n```\n{0}\n```".format(code))
        log_event(session_id, "validation_failed_initial", {"issues": issues})

        # Ask backend to repair BEFORE first execution
        synthetic_error = "StaticValidationError: " + "; ".join(issues)
        try:
            repair_resp = post_json(BASE_URL + "/repair", {
                "action_id": action_id,
                "code": code,
                "error": synthetic_error,
                "prompt": user_prompt,
                "context": context,
                "lang": "pyrevit",
                "note": "Fix static validation issues before execution.",
                "session_id": session_id,
                "target_keys": list(target_keys) if target_keys else []
            }) or {}
            repaired_once = (repair_resp.get("code", "") or "").strip()
            if repaired_once:
                code = normalize_code(repaired_once)
                outpane.print_md("**Code repaired after static validation.**")
        except Exception as e:
            outpane.print_md("⚠️ **Backend error while repairing code (pre-run)**:\n```\n{0}\n```".format(str(e)))
            log_event(session_id, "backend_error", {
                "stage": "repair_initial",
                "error": str(e)
            })
            # continue with original code, but we already showed issues

    outpane.print_md("CREATION CODE? : " + str(looks_like_creator(code)))
    if not looks_like_creator(code):
        outpane.print_md("_Heads-up: generated code may not create elements; the repair loop may adjust it._")

    log_event(session_id, "generated", {
        "code_len": len(code),
        "code_md5": None,
        "issues": issues
    })

    # ---------- Verification helpers ----------

    def delta_ok(after_counts):
        """
        Check if counts moved in the right direction:
        - If we have specific target_keys, at least one of them must increase.
        - Otherwise, any main category (except 'all') may increase.
        """
        if target_keys:
            for k in target_keys:
                if k in after_counts and after_counts.get(k, 0) > before.get(k, 0):
                    return True
            return False

        main_keys = [k for k in after_counts.keys() if k != "all"]
        for k in main_keys:
            if after_counts.get(k, 0) > before.get(k, 0):
                return True
        return False

    def properties_ok():
        """
        Domain-specific property checks.
        """
        ok = True
        if "floors" in target_keys:
            ok = ok and _any_floor_area_positive(doc)
        if "walls" in target_keys and exp_len_ft:
            ok = ok and _has_wall_near_length(doc, exp_len_ft, tol_ratio=0.10)
        return ok

    # ---------- Execution + repair loop ----------
    fixed = code
    retries = 0

    while True:
        try:
            fixed = try_run_with_repairs(uiapp, user_prompt, fixed, context, outpane, session_id, action_id)
        except Exception as e:
            outpane.print_md("⚠️ **Execution error**:\n```\n{0}\n```".format(str(e)))
            log_event(session_id, "exec_exception", {"error": str(e)})
            raise

        after = model_counts(doc)
        outpane.print_md("**Post-apply counts (cycle {0})**: {1}".format(
            retries, json.dumps(after)
        ))

        counts_ok = delta_ok(after)
        props_ok = properties_ok()

        # If everything looks good, we’re done
        if counts_ok and props_ok:
            log_event(session_id, "end_success", {"counts_after": after})
            return fixed

        # If we’ve reached max retries, bail out
        if retries >= 2:
            log_event(session_id, "end_error", {
                "counts_after": after,
                "counts_ok": counts_ok,
                "properties_ok": props_ok
            })
            raise Exception(
                "Applied but verification still failed after two repair cycles. "
                "Please tweak the prompt or narrow the request."
            )

        # Otherwise, go into a repair cycle
        retries += 1
        missing = []
        if not counts_ok:
            missing.append("counts")
        if not props_ok:
            missing.append("properties")

        outpane.print_md("**Verification failed ({0}). Repair cycle {1}…**".format(
            ", ".join(missing), retries
        ))

        # Build a JSON-like error string for the LLM
        verification_info = {
            "type": "NoOpOrPropertyError",
            "counts_ok": counts_ok,
            "properties_ok": props_ok,
            "expected_targets": sorted(list(target_keys)) if target_keys else ["any"],
            "before_counts": before,
            "after_counts": after,
            "expected_length_ft": exp_len_ft,
        }
        synthetic_error = "VerificationError: " + json.dumps(verification_info)

        try:
            resp = post_json(BASE_URL + "/repair", {
                "code": fixed,
                "action_id": action_id,
                "error": synthetic_error,
                "prompt": user_prompt,
                "context": context,
                "lang": "pyrevit",
                "note": (
                    "Ensure requested category is created and verification checks pass "
                    "(floor area > 0; wall length near request)."
                ),
                "session_id": session_id,
                "target_keys": list(target_keys) if target_keys else []
            }) or {}
        except Exception as e:
            outpane.print_md("⚠️ **Backend error during repair cycle {0}**:\n```\n{1}\n```".format(
                retries, str(e)
            ))
            log_event(session_id, "backend_error", {
                "stage": "repair_cycle",
                "cycle": retries,
                "error": str(e)
            })
            # Can’t repair → stop
            log_event(session_id, "end_error", {"counts_after": after})
            raise Exception(
                "Verification failed and repair step errored out. "
                "Please try a different prompt."
            )

        repaired = normalize_code((resp.get("code", "") or fixed).strip())

        # If repair produced no change, don’t loop forever
        if repaired == fixed:
            outpane.print_md("_Repair produced no change; stopping repair loop._")
            log_event(session_id, "end_error", {
                "counts_after": after,
                "reason": "repair_no_change",
                "counts_ok": counts_ok,
                "properties_ok": props_ok
            })
            raise Exception(
                "Verification still failed and repair could not improve the code. "
                "Please tweak the prompt."
            )

        fixed = repaired
        outpane.print_md("**Counts after repair cycle {0}**: {1}".format(
            retries, json.dumps(model_counts(doc))
        ))


