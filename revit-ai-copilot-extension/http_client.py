# -*- coding: utf-8 -*-
"""
HTTP client functions for API communication and logging.
"""
import json, uuid, hashlib
from System.Net import WebClient
from System.Text import Encoding
from config import BASE_URL

def post_json(url, payload_dict):
    client = WebClient()
    try:
        client.Encoding = Encoding.UTF8
        client.Headers.Add("Content-Type", "application/json; charset=utf-8")
        body = json.dumps(payload_dict, ensure_ascii=True)
        txt = client.UploadString(url, "POST", body)
        return json.loads(txt)
    finally:
        client.Dispose()

def get_json(url):
    client = WebClient()
    try:
        client.Encoding = Encoding.UTF8
        txt = client.DownloadString(url)
        return json.loads(txt)
    finally:
        client.Dispose()

# ---- logging helper ----------
def new_session_id():
    return str(uuid.uuid4())

def md5(text):
    try:
        return hashlib.md5((text or "").encode("utf-8")).hexdigest()
    except:
        return None

def log_event(session_id, event, data=None):
    try:
        post_json(BASE_URL + "/log/event", {
            "session_id": session_id,
            "event": event,
            "data": data or {}
        })
    except:
        pass

# global LOG_EVENTS
def global_log_event(session_id, action_id, data=None):
    try:
        post_json(BASE_URL + "/global-log/event", {
            "session_id": session_id,
            "action_id": action_id,
            "data": data or {}
        })
    except:
        pass

# ---------------- guidance client --------------
GUIDANCE = {"meta": {"version": "?"}, "forbidden_snippets": []}

def refresh_guidance():
    global GUIDANCE
    import re
    import config
    from validation import FORBIDDEN
    try:
        resp = get_json(BASE_URL + "/guidance")
        GUIDANCE = resp.get("guidance", {}) or {}
        config.GUIDANCE_VERSION = str(resp.get("version", GUIDANCE.get("meta", {}).get("version", "?")))
        # extend local validator with server forbidden list
        extra = GUIDANCE.get("forbidden_snippets", []) or []
        FORBIDDEN.extend([re.escape(x) for x in extra if isinstance(x, basestring)])
    except Exception:
        config.GUIDANCE_VERSION = "n/a"

