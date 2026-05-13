from typing import Any, Dict

import json
from pathlib import Path
from typing import Any, Dict

BASE_DIR = "detailed_logs"

def json_diff(json1: Dict[str, Any], json2: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    """
    Compare json2 against json1 and return what changed in json2.
    
    Returns:
        A dict mapping "key paths" (like 'meta.timestamp' or 'elements.level_details')
        to the value from json2 wherever:
          - the key was added in json2, or
          - the value is different between json1 and json2, or
          - (optionally) the key was removed from json2 (then value is None).
    """
    diffs: Dict[str, Any] = {}

    # union of keys from both dicts
    for key in json1.keys() | json2.keys():
        path = f"{prefix}.{key}" if prefix else key

        if key not in json1:
            # key added in json2
            diffs[path] = json2[key]
        elif key not in json2:
            # key removed in json2 (include or comment out if not needed)
            diffs[path] = None
        else:
            v1, v2 = json1[key], json2[key]

            if isinstance(v1, dict) and isinstance(v2, dict):
                # recursive compare for nested dicts
                nested_diffs = json_diff(v1, v2, path)
                diffs.update(nested_diffs)
            else:
                # for lists / primitives: compare directly
                if v1 != v2:
                    diffs[path] = v2

    return diffs

def load_latest_curr_context(session_id: str) -> Dict[str, Any]:
    """
    Given a session_id, load `<session_id>.json` and return the latest curr_context.

    Assumes file structure like:
      {
        "session_id": "...",
        ...
        "action_list": [
          {
            "action_id": "...",
            "llm_attempts": [
              { "curr_context": {...}, ... },
              ...
            ],
            ...
          },
          ...
        ]
      }

    We take:
      last_action = action_list[-1]
      last_attempt = last_action["llm_attempts"][-1]
      return last_attempt["curr_context"]
    """
    file_path = Path(BASE_DIR) / f"session-{session_id}.json"

    # Load JSON file
    try:
        with file_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"Session file not found: {file_path}")
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in file {file_path}: {e}")

    action_list = data.get("action_list", [])
    if not action_list:
        raise ValueError("No 'action_list' found in session JSON")

    last_action = action_list[-1]
    llm_attempts = last_action.get("llm_attempts", [])
    if not llm_attempts:
        raise ValueError("No 'llm_attempts' found in last action")

    last_attempt = llm_attempts[-1]

    model_context = last_attempt.get("model_context")

    if model_context is None:
        raise ValueError("'model_context' missing in last llm_attempt")

    curr_context = model_context.get("curr_context")
    if curr_context is None:
        raise ValueError("'curr_context' missing in model_context")

    return curr_context

# Uncomment to test the function

# ctx1 = load_latest_curr_context("session-94127e6a-0b67-4f1a-b912-099f4819251e")
# ctx2 = load_latest_curr_context("session-ce02eb11-1236-4b74-a05d-750e8ef44fe5")

# diffs = json_diff(ctx1, ctx2)
# print(diffs)


