# -*- coding: utf-8 -*-
"""
Configuration constants, session handling, and utility functions.
"""
import os
from System.Diagnostics import Process

# --------------------- CONFIG ---------------------
BASE_URL = "http://127.0.0.1:8000"
MAX_REPAIR_ATTEMPTS = 15
DEBUG_MAX_TRACE = 1200
DIFF_MAX_LINES = 50
MAX_LIST_ITEMS = 50
GUIDANCE_VERSION = "loading..."

# ---- Per-process session handling (TEMP + Revit PID) ----
REVIT_PID = str(Process.GetCurrentProcess().Id)
TMPDIR = os.environ.get("TEMP") or os.path.expanduser("~")
SESSION_GLOB = os.path.join(TMPDIR, "bimcopilot_session_*.json")

def _session_file():
    return os.path.join(TMPDIR, "bimcopilot_session_{0}.json".format(REVIT_PID))

# unit conversions
FT_TO_M = 0.3048
FT2_TO_M2 = 0.09290304
FT3_TO_M3 = 0.028316846592

# ---- ASCII sanitizer ----
_REPL = {
    u"\u00b2": "^2", u"\u00b3": "^3", u"\u00b0": " deg", u"\u00d7": "x",
    u"\u2013": "-", u"\u2014": "-", u"\u2018": "'", u"\u2019": "'",
    u"\u201c": '"', u"\u201d": '"', u"\u00a0": " ", u"\u2022": "*"
}

def sanitize_text(s):
    if s is None:
        return ""
    try:
        t = u"" + s
    except:
        t = str(s)
    for k, v in _REPL.items():
        t = t.replace(k, v)
    return u"".join((ch if ord(ch) < 128 else "?") for ch in t)

