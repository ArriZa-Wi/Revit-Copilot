# file_logger.py
import json
import os
import time
import uuid
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

# Configure where session JSONL files live
LOG_DIR = Path("detailed_logs")
LOG_DIR.mkdir(exist_ok=True)

# Configure logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')

def _now_ts() -> float:
    return time.time()

def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def read_and_print_json(session_id):
    file_path = LOG_DIR / f"session-{session_id}.json"
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data
    except FileNotFoundError:
        logging.error(f"File '{file_path}' not found.")
    except json.JSONDecodeError:
        logging.error("The file is not a valid JSON.")
    except Exception as e:
        logging.exception(f"Unexpected error: {e}")
    return None

def _write_jsonl_line(session_id: str, record: Dict[str, Any]) -> None:
    fn = LOG_DIR / f"session-{session_id}.json"
    try:
        s = json.dumps(record, ensure_ascii=False)
        with open(fn, "w", encoding="utf-8") as f:
            f.write(s + "\n")
            f.flush()
            os.fsync(f.fileno())
    except OSError as e:
        logging.error(f"Failed to write to file '{fn}': {e}")
    except Exception as e:
        logging.exception(f"Unexpected error while writing to file: {e}")

# ---------------------------
# Event creators (JSONL)
# ---------------------------

def start_action(session_id: str, user_prompt: str, username: str, customer_id: str, machine_name: str, environment_metadata: str) -> str:
    if not session_id or not user_prompt:
        logging.error("Invalid session_id or user_prompt provided.")
        raise ValueError("session_id and user_prompt must be non-empty strings.")

    action_id = f"run_{uuid.uuid4().hex[:12]}"

    # Check if the session file already exists
    file_path = LOG_DIR / f"session-{session_id}.json"
    if file_path.exists():
        existing_data = read_and_print_json(session_id)
        if existing_data:
            action_list = existing_data.get("action_list", [])
            
            # Check if there are existing actions
            if action_list:
                action_list.append({
                    "action_id": action_id,
                    "user_prompt": user_prompt,
                    "timestamp": _now_iso(),
                    "llm_attempts": []
                })
                try:
                    _write_jsonl_line(session_id, existing_data)
                except Exception as e:
                    logging.exception(f"Failed to append action for session '{session_id}': {e}")
                    raise
                return action_id

    # If no existing file or action, follow the existing flow
    rec = {
        "session_id": session_id,
        "username": username,
        "customer_id": customer_id,
        "machine_name": machine_name,
        "environment_metadata": environment_metadata,
        "action_list": [
            {
                "action_id": action_id,
                "user_prompt": user_prompt,
                "timestamp": _now_iso(),
                "llm_attempts": []
            }
        ],
    }
    try:
        _write_jsonl_line(session_id, rec)
    except Exception as e:
        logging.exception(f"Failed to start action for session '{session_id}': {e}")
        raise
    return action_id

def add_attempt(
    session_id: str,
    action_id: str,
    iteration_id: int,
    model_name: str,
    final_prompt: str,
    error_msg: Optional[str],
    event: str,
    curr_context: Dict[str, Any],
    status: str,
    fixed_code: str,
    prev_code: Optional[str] = None,
    element_diff: Optional[Dict[str, Any]] = None,
    llm_response_data: Optional[Dict[str, Any]] = None,
) -> None:
    if not session_id or not action_id:
        logging.error("Invalid session_id or action_id provided.")
        raise ValueError("session_id and action_id must be non-empty strings.")

    existing_data = read_and_print_json(session_id)
    if not existing_data:
        logging.error(f"Session '{session_id}' not found.")
        return

    for action in existing_data.get("action_list", []):
        if action["action_id"] == action_id:

            attempts = action.get("llm_attempts", [])

            last_iteration = attempts[-1] if attempts else None
            next_iteration_id = (last_iteration["iteration_id"] + 1) if last_iteration and last_iteration.get("iteration_id") is not None else 0

            rec = {
                "iteration_id": next_iteration_id,
                "model_name": model_name,
                "final_prompt": final_prompt,
                "event": event,
                "model_context": {
                    "curr_context": curr_context, 
                    "element_diff": element_diff or {}
                },
                "status": status,
                "timestamp": _now_iso(),
                "llm_response_data": llm_response_data,
                "code_validation": {
                    "fixed_code": fixed_code,
                    "prev_code": prev_code,
                    "error_msg": error_msg,
                },
            }

            action["llm_attempts"].append(rec)
            try:
                _write_jsonl_line(session_id, existing_data)
            except Exception as e:
                logging.exception(f"Failed to add attempt for session '{session_id}': {e}")
                raise
            return

    logging.warning(f"Action ID '{action_id}' not found in session '{session_id}'.")


def finish_action(
    session_id: str,
    action_id: str,
    final_status: str,
    final_error: Optional[str],
) -> None:
    if not session_id or not action_id:
        logging.error("Invalid session_id or action_id provided.")
        raise ValueError("session_id and action_id must be non-empty strings.")

    existing_data = read_and_print_json(session_id)
    if not existing_data:
        logging.error(f"Session '{session_id}' not found.")
        return

    for action in existing_data.get("action_list", []):
        if action["action_id"] == action_id:
            action.update({
                "final_status": final_status,
                "final_error": final_error,
            })
            try:
                _write_jsonl_line(session_id, existing_data)
            except Exception as e:
                logging.exception(f"Failed to finish action for session '{session_id}': {e}")
                raise
            return

    logging.warning(f"Action ID '{action_id}' not found in session '{session_id}'.")

# ---------------------------
# Replay / helper utilities
# ---------------------------

def _session_file_path(session_id: str) -> Path:
    return LOG_DIR / f"session-{session_id}.json"

def replay_session(session_id: str) -> Dict[str, Any]:
    fn = _session_file_path(session_id)
    if not fn.exists():
        logging.warning(f"Session file '{fn}' does not exist.")
        return {"session_id": session_id, "actions": {}}

    actions: Dict[str, Dict[str, Any]] = {}

    with fn.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                logging.warning(f"Invalid JSON line in session file '{fn}': {line}")
                continue

            et = rec.get("event_type")
            aid = rec.get("action_id")
            payload = rec.get("payload", {})

            if et == "start_action":
                actions.setdefault(aid, {
                    "userPrompt": payload.get("userPrompt"),
                    "timestamp": payload.get("timestamp"),
                    "attached_files": rec.get("attached_files", []),
                    "attempts": [],
                    "final_status": "pending",
                    "final_error": None,
                    "selection_snapshot": {},
                })
            elif et == "add_attempt":
                actions.setdefault(aid, {}).setdefault("attempts", []).append(payload.copy())
            elif et == "finish_action":
                actions.setdefault(aid, {}).update({
                    "final_status": payload.get("final_status"),
                    "final_error": payload.get("final_error"),
                    "selection_snapshot": payload.get("selection_snapshot", {}),
                })
            else:
                logging.warning(f"Unknown event type '{et}' in session file '{fn}'.")

    return {"session_id": session_id, "actions": actions}

def read_last_action(session_id: str) -> Optional[Dict[str, Any]]:
    """
    Return the most recent action (by append order) with its aggregated data, or None.
    """
    session_state = replay_session(session_id)
    actions = session_state.get("actions", {})
    if not actions:
        return None
    # actions keys are arbitrary; maintain insertion order by reading file (replay preserves insertion)
    # to get "last", we can read file once from the end. Simpler: return last key in actions (python 3.7+ preserves insertion)
    last_key = list(actions.keys())[-1]
    out = actions[last_key]
    out["action_id"] = last_key
    return out
