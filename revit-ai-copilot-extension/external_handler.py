# -*- coding: utf-8 -*-
"""
ExternalEvent handler for BIM Copilot (Revit-side).

WHY THIS EXISTS
---------------
When our UI is modeless (WPF Window shown with .Show()), its button-click
handlers are NOT guaranteed to run inside a valid Revit API context.

Revit API calls (even read-only ones like collectors, parameter reads, etc.)
must execute inside an approved API context. The safest/standard solution is:

  - UI thread -> places a "job" dict on this handler (self.current_job)
  - UI thread -> calls ExternalEvent.Raise()
  - Revit main thread -> calls Execute(), where we run the job safely

This file is the "Revit-safe" execution boundary:
  - Only Revit API touching work should happen here
  - Network calls (HTTP) should NOT happen here
"""

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from Autodesk.Revit.UI import IExternalEventHandler

# Model context (Revit API reads)
from model_helpers import get_model_summary

# Static validation (no Revit API usage; safe anywhere, but we run here for telemetry parity)
from validation import validate_code

# Execution runner that starts/commits transactions and can self-repair via backend
from execution import try_run_with_repairs

# Verification helpers: counts + optional property checks
from verification import model_counts, _any_floor_area_positive, _has_wall_near_length

# Telemetry logging (HTTP) - NOTE: called best-effort; we do not want this to block execution
from http_client import log_event


class CopilotExternalHandler(IExternalEventHandler):
    """
    Shared ExternalEvent handler.

    The UI sets:
        self.current_job = { ... }
    then calls:
        external_event.Raise()

    Later, Revit calls Execute() on the main Revit thread, inside a valid API context.
    Execute() then dispatches to a private method based on job["kind"].

    Job format (examples)
    ---------------------
    1) Context read:
        {
          "kind": "show_context",
          "on_completed": <callable(result_dict)>
        }

    2) Run code:
        {
          "kind": "run",
          "code": "<python>",
          "prompt": "<user prompt>",
          "session_id": "<guid>",
          "action_id": "<backend action id>",
          "outpane": <pyrevit output pane>,
          "before_counts": { ... },         # optional (autopipeline verification)
          "target_keys": ["walls", ...],    # optional
          "expected_length_ft": 25.0,       # optional
          "on_completed": <callable(result_dict)>
        }
    """

    def __init__(self, uiapp):
        # UIApp is the bridge to ActiveUIDocument, Application, etc.
        self.uiapp = uiapp

        # Single-slot job storage.
        # IMPORTANT: if UI raises events rapidly, jobs can overwrite each other.
        # Consider later upgrading this to a FIFO queue (deque), or disabling buttons while busy.
        self.current_job = None

    def Execute(self, app):
        """
        Called by Revit (on the Revit main thread) when the ExternalEvent is processed.

        We:
          1) Pull current_job
          2) Clear it (prevents accidental double-execution)
          3) Dispatch based on job["kind"]

        NOTE: Keep this method fast. Do NOT do HTTP calls or long blocking work here.
        """
        job = self.current_job
        self.current_job = None

        if not job:
            return

        kind = job.get("kind")

        # Add new job kinds as you refactor more buttons:
        # - "autopipeline" (if you ever decide to run part of it here)
        # - "apply_patch"
        # etc.
        if kind == "show_context":
            self._do_show_context(job)
        elif kind == "run":
            self._do_run(job)

    def _do_show_context(self, job):
        """
        Revit-safe READ operation.

        Purpose:
          Build the context summary used by:
            - Generate Script
            - Suggest Next Steps
            - Compose-and-Generate
            - Chat context injection
          and also return "before" model counts so the UI can do delta-based verification.

        Returns via callback:
          {
            "summary": <dict>,
            "counts": <dict>   # counts BEFORE any apply/run
          }
        """
        try:
            uidoc = self.uiapp.ActiveUIDocument

            # If no document is open, most Revit API operations are invalid.
            if uidoc is None or uidoc.Document is None:
                result = {"error": "No active Revit document is open."}
            else:
                doc = uidoc.Document

                # get_model_summary() may use collectors/parameters/views and MUST be inside API context.
                summary = get_model_summary(doc, self.uiapp)

                # model_counts() also uses collectors; same rule.
                before = model_counts(doc)

                # Return both in one payload so UI doesn't need separate calls.
                result = {"summary": summary, "counts": before}

        except Exception as ex:
            # Return error string so UI can show it; avoid raising exceptions out of Execute().
            result = {"error": str(ex)}

        # Hand result back to UI
        callback = job.get("on_completed")
        if callable(callback):
            callback(result)

    def _do_run(self, job):
        """
        Revit-safe WRITE operation.

        Purpose:
          Execute the provided Python code in a valid API context using try_run_with_repairs(),
          which will wrap execution in Revit transactions and can request repairs if execution fails.

        Also performs OPTIONAL verification for autopipeline:
          - counts_ok: did at least one requested category increase compared to before_counts?
          - properties_ok: if floors requested, ensure floor area > 0
                          if walls requested AND expected_length_ft provided, ensure at least one wall
                          near that length (within tolerance)

        Returns via callback:
          {
            "fixed": <final code that ran>,
            "counts_after": <dict>,
            "counts_ok": <bool>,
            "properties_ok": <bool>
          }
        """
        try:
            uidoc = self.uiapp.ActiveUIDocument
            if uidoc is None or uidoc.Document is None:
                result = {"error": "No active Revit document is open."}
            else:
                doc = uidoc.Document

                # ---- Inputs provided by UI ----
                code = job.get("code", "") or ""
                prompt = job.get("prompt", "") or ""
                session_id = job.get("session_id")          # may be None; still fine
                action_id = job.get("action_id", "") or ""  # backend trace id
                outpane = job.get("outpane")                # pyRevit output pane for markdown logs

                # ---- Optional verification inputs (used by auto-repair pipeline) ----
                before_counts = job.get("before_counts") or {}
                target_keys = job.get("target_keys") or []          # ex: ["walls", "floors"]
                expected_length_ft = job.get("expected_length_ft")  # float or None

                # Context is used by backend prompts and by try_run_with_repairs
                context = get_model_summary(doc, self.uiapp)

                # Static validation is informational here.
                # We log issues, but we DO NOT block execution inside the handler.
                issues = validate_code(code)

                # Best-effort telemetry logging:
                # We do not want logging failures to break execution.
                try:
                    log_event(session_id, "start_manual_run", {
                        "prompt": prompt,
                        "issues": issues,
                        "action_id": action_id
                    })
                except:
                    pass

                # This is the core Revit-safe operation:
                # - starts transaction(s)
                # - runs code
                # - if error occurs, hits backend for repairs and retries
                fixed = try_run_with_repairs(
                    self.uiapp,
                    prompt,
                    code,
                    context,
                    outpane,
                    session_id,
                    action_id
                )

                # Collect post-run counts
                after = model_counts(doc)

                try:
                    log_event(session_id, "end_success", {
                        "counts_after": after,
                        "action_id": action_id
                    })
                except:
                    pass

                # ----------------------------------------------------
                # Optional verification (for Create & Apply Auto-Repair)
                # ----------------------------------------------------
                # Default to True so manual runs don't fail due to missing verification inputs.
                counts_ok = True
                properties_ok = True

                # (1) Counts verification
                # If targets were inferred, require at least one of those categories to increase.
                # If no targets were provided, fallback to "any meaningful category increased".
                try:
                    tset = set(target_keys) if target_keys else set()

                    if before_counts and after:
                        if tset:
                            counts_ok = False
                            for k in tset:
                                if after.get(k, 0) > before_counts.get(k, 0):
                                    counts_ok = True
                                    break
                        else:
                            counts_ok = False
                            for k in after.keys():
                                if k == "all":
                                    continue
                                if after.get(k, 0) > before_counts.get(k, 0):
                                    counts_ok = True
                                    break
                except:
                    # If verification logic itself errors, don't block the user.
                    counts_ok = True

                # (2) Property verification
                # Extra sanity checks to catch "created wrong thing" or "created invalid element".
                try:
                    if "floors" in (target_keys or []):
                        # Ensure at least one floor has positive area (helps detect zero-area failures)
                        properties_ok = properties_ok and _any_floor_area_positive(doc)

                    if "walls" in (target_keys or []) and expected_length_ft:
                        # Ensure at least one wall is roughly the requested length
                        properties_ok = properties_ok and _has_wall_near_length(
                            doc,
                            expected_length_ft,
                            tol_ratio=0.10  # +/-10% tolerance
                        )
                except:
                    properties_ok = True

                # Final payload back to UI
                result = {
                    "fixed": fixed,
                    "counts_after": after,
                    "counts_ok": counts_ok,
                    "properties_ok": properties_ok
                }

        except Exception as ex:
            # Any unhandled exception in Execute should be converted to an error payload.
            result = {"error": str(ex)}

        callback = job.get("on_completed")
        if callable(callback):
            callback(result)

    def GetName(self):
        """
        Revit uses this for identifying the handler in debug contexts.
        """
        return "BIM Copilot External Handler"
