# -*- coding: utf-8 -*-
from fastapi import FastAPI, Request
from pydantic import BaseModel
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv
from openai import OpenAI
import os, re, json, time, pathlib

from file_logger import start_action, add_attempt, finish_action, read_last_action, read_and_print_json, _write_jsonl_line, _now_iso
import logging

from helpers import load_latest_curr_context, json_diff

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import logging

# ---------------- config ----------------
load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=OPENAI_API_KEY)

# Renamed to match the new UI branding
app = FastAPI(title="BIM Copilot Middleware")

# simple file logging
LOG_DIR = pathlib.Path("logs")
LOG_DIR.mkdir(exist_ok=True)

# simple file logging
FULL_LOG_DIR = pathlib.Path("detailed_logs")
FULL_LOG_DIR.mkdir(exist_ok=True)

# ---- ASCII sanitizer to keep replies safe for the client ----
_REPL = {
    u"\u00b2": "^2", u"\u00b3": "^3", u"\u00b0": " deg", u"\u00d7": "x",
    u"\u2013": "-",  u"\u2014": "-",  u"\u2018": "'",   u"\u2019": "'",
    u"\u201c": '"',  u"\u201d": '"',  u"\u00a0": " ",   u"\u2022": "*",
}
def ascii_sanitize(text: Optional[str]) -> str:
    if text is None:
        return ""
    t = str(text)
    for k, v in _REPL.items():
        t = t.replace(k, v)
    t = "".join(ch if ord(ch) < 128 else "?" for ch in t)
    return t

# ---------------- guidance loading (NEW) ----------------
GUIDANCE_PATH = pathlib.Path("guidance/default.json")

def _load_guidance():
    try:
        txt = GUIDANCE_PATH.read_text(encoding="utf-8")
        return json.loads(txt)
    except Exception:
        # minimal fallback so the app still runs
        return {"version": "v1.2-min", "style": {"ascii_only": True}, "rules": [], "geometry": {}, "error_hints": {}, "templates": {}}

GUIDANCE = _load_guidance()

def guidance_block_from_json(g: Dict[str, Any]) -> str:
    """Turn the JSON guidance into a concise text block injected into LLM prompts."""
    lines = []
    v = g.get("version", "v?")
    lines.append("Guidance version: " + str(v))

    # style (units etc.)
    style = g.get("style", {})
    if style:
        lines.append("Style:")
        if "units" in style: lines.append("- Preferred units: " + str(style["units"]))
        if style.get("ascii_only", False): lines.append("- ASCII-only output (no smart quotes/superscripts).")

    # core rules
    rules = g.get("rules", [])
    if rules:
        lines.append("Rules:")
        for r in rules:
            lines.append("- " + r)

    # dedupe hints
    dedupe = (g.get("geometry", {}) or {}).get("dedupe", {})
    if dedupe.get("walls"):
        tol_m = float(dedupe.get("overlap_tolerance_m", 0.005))
        lines.append(
            "- De-dup walls: BEFORE creating a wall, search the same level for a colinear/overlapping wall "
            "within {:.4f} m tolerance; if found, REUSE it and update height/constraints rather than creating a new one.".format(tol_m)
        )

    return "\n".join(lines)

# ---------------- request models ----------------
class GenReq(BaseModel):
    username: str
    customer_id: str
    machine_name: Optional[str] = None
    environment_metadata: Optional[Dict[str, Any]] = None
    prompt: str
    context: Dict[str, Any]
    lang: str = "pyrevit"
    mode: str = "generate"   # "generate" | "continue"
    session_id: Optional[str] = None
    target_keys: List[str] = []  # Default to empty list

class ExplainReq(BaseModel):
    code: str
    session_id: Optional[str] = None

class RepairReq(BaseModel):
    code: str
    error: str
    prompt: str
    context: Dict[str, Any]
    lang: str = "pyrevit"
    note: Optional[str] = None
    session_id: Optional[str] = None
    target_keys: List[str] = []  # Default to empty list
    action_id: Optional[str] = None

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatReq(BaseModel):
    messages: List[ChatMessage]
    system: str = "You are a friendly BIM/Revit copilot. Chat conversationally. Do not return code unless the user explicitly asks for code."
    temperature: float = 0.3
    session_id: Optional[str] = None
    context: Optional[Dict[str, Any]] = None  # attach latest model snapshot

# logging models

class InternalLogEvent(BaseModel):
    session_id: str
    action_id: Optional[str] = None
    # event: str
    data: Optional[Dict[str, Any]] = None

class Test(BaseModel):
    prompt: str

class LogEvent(BaseModel):
    session_id: str
    event: str
    data: Optional[Dict[str, Any]] = None

class GlobalLogEvent(BaseModel):
    session_id: str
    action_id: str
    data: Optional[Dict[str, Any]] = None

# ---------------- prompt composers ---------
with open("rules.txt", "r") as f:
    RULES_BLOCK = f.read()

def compose_prompt(
    user_prompt: str,
    context: Dict[str, Any],
    lang: str,
    mode: str,
    target_keys: List[str],
    memory_fragment: Optional[str] = None,
) -> str:
    target = "Python (Revit API via pyRevit)" if lang == "pyrevit" else "Python in a Dynamo node"
    task = "Generate code to safely perform the user task"
    gblock = guidance_block_from_json(GUIDANCE)

    # If no memory yet, keep it explicit but short
    mem_text = memory_fragment or "No prior memory for this session."

    return (
        "You are a BIM Copilot assistant.\n"
        "Target: {target}\n"
        "Task: {task}\n\n"
        "SESSION MEMORY (use for consistency, do not reprint directly):\n"
        "{mem}\n\n"
        "Model summary (JSON): {ctx}\n"
        "User request: {user}\n\n"
        "{rules}\n\n"
        "Project guidance:\n{guidance}\n"
        "target_keys:\n{keys}\n"
    ).format(
        target=target,
        task=task,
        mem=mem_text,
        ctx=json.dumps(context, ensure_ascii=True),
        user=user_prompt,
        rules=RULES_BLOCK,
        guidance=gblock,
        keys=target_keys,
    )

def _repair_hints_from_error(err: str) -> str:
    err_low = (err or "").lower()
    hints = []
    if "no public constructors" in err_low and "level" in err_low:
        hints.append("Do not call Level(); use Level.Create(doc, elevation_ft) or fetch an existing Level.")
    if "level 'level 1' not found" in err_low or ("level '" in err_low and "' not found" in err_low):
        hints.append("If a named Level is missing, create it (Level.Create) or choose the first available Level.")
    if "curve argument is not valid for wall creation" in err_low:
        hints.append("For Wall.Create, the baseline must be horizontal at level elevation (z = level.Elevation).")
    if "wall type not found" in err_low or ("none type" in err_low and "id" in err_low):
        hints.append("Fetch a WallType via FilteredElementCollector(doc).OfClass(WallType) or OfCategory(OST_Walls).WhereElementIsElementType().")
    if "expected ilist[curve]" in err_low or "got curveloop" in err_low or "got line" in err_low:
        hints.append("Use Floor.Create(doc, List[CurveLoop] loops, floorType.Id, level.Id). Build a CurveLoop and wrap in a list.")
    if "already has started" in err_low and "transaction" in err_low:
        hints.append("Avoid starting a Transaction if one is already open.")
    if not hints:
        return ""
    return "\n\nHints:\n" + "\n".join("- " + h for h in hints)

def compose_repair_prompt(code: str, error: str, user_prompt: str, context: Dict[str, Any], lang: str, note: Optional[str], target_keys: List[str], memory_fragment: Optional[str] = None) -> str:
    target = "Python (Revit API via pyRevit)" if lang == "pyrevit" else "Python in a Dynamo node"
    err_short = (error or "")[:6000]  # cap size
    hints = _repair_hints_from_error(error)
    extra = ("\n\nClient note: " + note) if note else ""
    helpers = (
        "\n\nHelpers available at runtime: "
        "get_or_create_level(name, elev_ft), get_default_walltype(), "
        "plan_line(x0,y0,x1,y1, level), make_rect_floor(level,x0,y0,x1,y1), "
        "to_ft(m)."
    )
    gblock = "\nProject guidance:\n" + guidance_block_from_json(GUIDANCE)

    mem_text = memory_fragment or "No prior memory for this session."

    return (
        "You previously produced code for a Revit task.\n\n"
        "Target: {target}\n"
        "User request: {user}\n\n"
        "SESSION MEMORY (use for consistency, do not reprint directly):\n"
        "{mem}\n\n"
        "Model summary (JSON): {ctx}\n{guidance}\n\n"
        "target_keys:\n{keys}\n"
        "Here is your code that failed:\n"
        "---BEGIN CODE---\n{code}\n---END CODE---\n\n"
        "It crashed with this error/traceback:\n"
        "---BEGIN ERROR---\n{err}\n---END ERROR---\n"
        "{hints}{extra}{helpers}\n\n"
        "Repair the code. Keep it safe:\n"
        "- Use Transaction(...) correctly.\n"
        "- Never instantiate Level() directly; fetch by name or use Level.Create(doc, elevation_in_feet).\n"
        "- For Wall.Create, use a horizontal baseline at level elevation (z = level.Elevation); not a vertical line.\n"
        "- Fetch a WallType via FilteredElementCollector(doc).OfClass(WallType) or "
        "OfCategory(OST_Walls).WhereElementIsElementType.\n"
        "- Do not import or use os/sys/subprocess/shutil or perform file/network I/O.\n"
        "Return ONLY corrected Python code (no markdown fences, no prose).\n"
    ).format(
        target=target,
        user=user_prompt,
        mem=mem_text,
        ctx=json.dumps(context, ensure_ascii=True),
        guidance=gblock,
        keys=target_keys,
        code=code,
        err=err_short,
        hints=hints,
        extra=extra,
        helpers=helpers,
    )

# ---------------- small post-process & safety ----------------
FORBIDDEN_SNIPPETS: List[str] = [
    "import os", "import sys", "subprocess", "shutil.rmtree", "ctypes", "__import__(", "eval(", "exec("
]

def strip_code_fences(text: str) -> str:
    text = re.sub(r"^```(?:[a-zA-Z0-9_-]+)?", "", text.strip())
    text = re.sub(r"```$", "", text)
    return text.strip()

def basic_safety(code: str) -> List[str]:
    issues = []
    if not code or len(code) < 10:
        issues.append("Empty/too short code.")
    if len(code) > 60000:
        issues.append("Code too long.")
    for bad in FORBIDDEN_SNIPPETS:
        if bad in code:
            issues.append("Disallowed import or call: " + bad)
    # more robust Transaction check
    if not re.search(r"\bTransaction\s*\(", code):
        issues.append("No Transaction(...) found.")
    return issues

# ---------------- OpenAI wrappers ----------------
def generate_code_openai(full_prompt: str) -> str:
    resp = client.chat.completions.create(
        # model="gpt-4o-mini",
        model="gpt-4.1",    # This gives a tiny bit of flexibility while staying safe.
        temperature=0.1, 
        messages=[
            {"role": "system", "content": "You write safe, concise Revit API Python code."},
            {"role": "user", "content": full_prompt}
        ],
    )
    return resp.choices[0].message.content, resp.usage.prompt_tokens, resp.usage.completion_tokens

def explain_code_openai(code: str) -> str:
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0.1,
        messages=[{"role": "user", "content": "Explain this Revit Python code briefly:\n\n" + code}],
    )
    return resp.choices[0].message.content

def repair_code_openai(full_prompt: str) -> tuple:
    resp = client.chat.completions.create(
        # model="gpt-4o-mini",
        model="gpt-4.1",
        temperature=0.0,    # Because repairs must be precise, not creative.
        messages=[
            {"role": "system", "content": "You repair Revit API Python code safely and concisely."},
            {"role": "user", "content": full_prompt}
        ],
    )
    return resp.choices[0].message.content, resp.usage.prompt_tokens, resp.usage.completion_tokens

def chat_openai(messages: List[Dict[str, str]], system: str, temperature: float) -> str:
    msgs = [{"role": "system", "content": system}] + messages
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=temperature,
        messages=msgs,
    )
    return resp.choices[0].message.content

# ---------------- endpoints ----------------

@app.post("/test")
def test(le: Test):
    print("Test prompt received:", le.prompt)
    return {"ok": True}

# Setup logger
logging.basicConfig(level=logging.INFO)

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # Read the raw body
    body_bytes = await request.body()
    try:
        body = body_bytes.decode('utf-8')
    except Exception:
        body = str(body_bytes)
    
    logging.error(f"Validation error for request to {request.url}")
    logging.error(f"Request body: {body}")
    logging.error(f"Validation errors: {exc.errors()}")

    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors(), "body_received": body}
    )

@app.post("/compose-and-generate")
def compose_and_generate(req: GenReq):

    action_id = start_action(req.session_id, req.prompt, req.username, req.customer_id, machine_name=req.machine_name, environment_metadata=req.environment_metadata)

    prompt = compose_prompt(req.prompt, req.context, req.lang, req.mode, req.target_keys)
    
    raw, req_tokens, res_tokens = generate_code_openai(prompt)
    code = strip_code_fences(raw)

    add_attempt(
        session_id=req.session_id,
        action_id=action_id,
        iteration_id=0,
        model_name="gpt-5.1",
        final_prompt=prompt,
        error_msg=None,
        event="compose_and_generate",
        curr_context=req.context or {},
        status="Initial generation SUCCESS",
        fixed_code=code,
        prev_code=None,
        element_diff={},
        llm_response_data={
            "raw_response": raw,
            # "stripped_code": code,
            "req_token_count": req_tokens,
            "res_token_count": res_tokens,
        }
    )

    issues = basic_safety(code)

    # finish_action(req.session_id, action_id, final_status="success", final_error=None)

    return {"code": code, "issues": issues, "model": "openai:gpt-5.1", "action_id": action_id}

@app.post("/explain")
def explain(req: ExplainReq):
    explanation = explain_code_openai(req.code)
    return {"explanation": explanation, "model": "openai:gpt-4o-mini"}

@app.post("/repair")
def repair(req: RepairReq):

    # rp = compose_repair_prompt(req.code, req.error, req.prompt, req.context, req.lang, req.note, req.target_keys, memory_fragment=memory_fragment)
    rp = compose_repair_prompt(req.code, req.error, req.prompt, req.context, req.lang, req.note, req.target_keys)

    # 5) Call OpenAI to repair
    raw, req_tokens, res_tokens = repair_code_openai(rp)
    fixed = strip_code_fences(raw)

    print("req.action_id:", req.action_id)

    prev_model_context = load_latest_curr_context(req.session_id)
    curr_model_context = req.context

    diffs = json_diff(prev_model_context, curr_model_context)
    # print(diffs)

    add_attempt(
        session_id=req.session_id,
        action_id=req.action_id,
        iteration_id=None,  # Removed hardcoded value, will be calculated dynamically
        model_name="gpt-5.1",
        final_prompt=rp,
        error_msg=req.error,
        event="repair",
        curr_context=req.context or {},
        status="repair-pending",
        fixed_code=fixed,
        prev_code=req.code,
        element_diff=diffs,
        llm_response_data={
            "raw_response": raw,
            "req_token_count": req_tokens,
            "res_token_count": res_tokens
        }
    )

    # 7) Safety check as before
    issues = basic_safety(fixed)

    return {"code": fixed, "issues": issues, "model": "openai:gpt-5.1", "action_id": req.action_id}

@app.post("/chat")
def chat(req: ChatReq):
    sys_with_ctx = req.system + "\n\nOutput style: Use ASCII only (m^2, m^3; straight quotes; no superscripts or smart punctuation)."
    if req.context:
        sys_with_ctx += "\n\nModel context (JSON, metric+imperial):\n" + json.dumps(req.context, ensure_ascii=True)
    hist = [{"role": m.role, "content": ascii_sanitize(m.content)} for m in req.messages]
    reply_raw = chat_openai(hist, sys_with_ctx, req.temperature)
    reply = ascii_sanitize(reply_raw)
    return {"reply": reply, "model": "openai:gpt-4o-mini"}

# ---- logging & health ----
@app.post("/log/event")
def log_event_endpoint(le: LogEvent):
    fn = LOG_DIR / ("session-" + le.session_id + ".jsonl")
    with fn.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "event": le.event, "data": le.data}, ensure_ascii=False) + "\n")
    return {"ok": True}


# $body = @{ session_id = "abc123"; action_id = "abc123"; data = @{ msg = "ok" } } | ConvertTo-Json -Depth 10 Invoke-RestMethod -Uri http://127.0.0.1:8000/global-log/event -Method Post -Body $body -ContentType 'application/json'

@app.post("/global-log/event")
def global_log_event_endpoint(le: GlobalLogEvent):
    try:
        existing = read_and_print_json(le.session_id)
    except Exception as e:
        logging.exception(f"Failed to read session JSON for '{le.session_id}': {e}")
        return {"ok": False, "error": "failed to read session file"}

    if not existing:
        existing = {"session_id": le.session_id}

    ge = existing.get("backend_error", [])
    ge.append({"ts": time.time(), "data": le.data})
    existing["backend_error"] = ge

    try:
        _write_jsonl_line(le.session_id, existing)
    except Exception as e:
        logging.exception(f"Failed to write session JSON for '{le.session_id}': {e}")
        return {"ok": False, "error": "failed to write session file"}

    return {"ok": True}

@app.post("/internal-log")
def internal_log_event(le: InternalLogEvent):
    if not le.action_id:
        logging.error("internal_log_event called without action_id")
        return {"ok": False, "error": "missing action_id"}

    existing_data = read_and_print_json(le.session_id)
    if not existing_data:
        logging.error(f"Session '{le.session_id}' not found.")
        return {"ok": False, "error": "session not found"}
    
    print("ACTION IDIDIDIDIDd:", le.action_id)

    for action in existing_data.get("action_list", []):
        if action.get("action_id") == le.action_id:
            attempts: List[Dict[str, Any]] = action.get("llm_attempts", [])


            target = attempts[-1] if attempts else None

            if target:
                # merge incoming data into `llm_response_data` dict
                llm_resp = target.get("llm_response_data") or {}
                if not isinstance(llm_resp, dict):
                    # ensure it's a dict before merging
                    llm_resp = {"value": llm_resp}
                incoming = le.data or {}
                llm_resp.update(incoming)
                target["llm_response_data"] = llm_resp
            else:
                # no attempts yet — create an initial attempt record
                iteration_id = 0
                new_attempt = {
                    "iteration_id": iteration_id,
                    "model_name": None,
                    "final_prompt": None,
                    "event": "internal_log",
                    "model_context": {"curr_context": {}, "element_diff": {}},
                    "status": "pending",
                    "timestamp": _now_iso(),
                    "llm_response_data": le.data or {},
                    "code_validation": {"fixed_code": None, "prev_code": None, "error_msg": None},
                }
                attempts.append(new_attempt)
                action["llm_attempts"] = attempts

            try:
                _write_jsonl_line(le.session_id, existing_data)
            except Exception as e:
                logging.exception(f"Failed to add internal log for session '{le.session_id}': {e}")
                return {"ok": False, "error": "failed to write session file"}
            return {"ok": True}

    logging.warning(f"Action ID '{le.action_id}' not found in session '{le.session_id}'.")
    return {"ok": False, "error": "action not found"}

@app.post("/logs/reset")
def reset_logs():
    for p in LOG_DIR.glob("session-*.jsonl"):
        try: p.unlink()
        except: pass
    return {"ok": True}

@app.get("/logs/{sid}")
def get_logs(sid: str):
    fn = LOG_DIR / ("session-" + sid + ".jsonl")
    if not fn.exists(): return {"events": []}
    return {"events": [json.loads(x) for x in fn.read_text(encoding="utf-8").splitlines() if x.strip()]}

@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "BIM Copilot Middleware"}

# ---- expose current guidance (NEW) ----
@app.get("/guidance")
def get_guidance():
    return {"guidance": GUIDANCE}

@app.get("/")
def root():
    return {"ok": True, "service": "BIM Copilot Middleware"}
