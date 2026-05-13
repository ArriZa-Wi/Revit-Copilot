# BIM Copilot - Code Structure

This document explains the structure and responsibilities of each module in the BIM Copilot extension.

## Overview

The BIM Copilot codebase has been organized into multiple modules for better maintainability and readability. The main entry point is `script.py`, which imports all necessary modules and launches the UI.

## File Structure

### `script.py`
**Main Entry Point**

- Initializes CLR references for Revit API and WPF
- Imports the main UI class (`CopilotWindow`)
- Launches the application window
- Handles top-level exceptions

**Key Responsibilities:**
- Application bootstrap
- Error handling at the entry level

---

### `config.py`
**Configuration and Constants**

Contains all configuration constants, session management, and utility functions.

**Key Contents:**
- `BASE_URL`: API server endpoint
- `MAX_REPAIR_ATTEMPTS`: Maximum code repair iterations
- `DEBUG_MAX_TRACE`: Maximum traceback length for debugging
- `DIFF_MAX_LINES`: Maximum lines in code diffs
- `MAX_LIST_ITEMS`: Maximum items in model summaries
- `GUIDANCE_VERSION`: Current guidance version string
- Session file management (`_session_file()`, `SESSION_GLOB`)
- Unit conversion constants (feet to meters, etc.)
- Text sanitization function (`sanitize_text()`)

**Key Responsibilities:**
- Centralized configuration management
- Session persistence across Revit instances
- ASCII text sanitization for API communication

---

### `http_client.py`
**HTTP Communication and API Client**

Handles all HTTP requests to the backend API server and logging functionality.

**Key Functions:**
- `post_json(url, payload_dict)`: POST JSON requests
- `get_json(url)`: GET JSON requests
- `new_session_id()`: Generate unique session IDs
- `md5(text)`: Hash generation for code tracking
- `log_event(session_id, event, data)`: Event logging
- `refresh_guidance()`: Fetch and update guidance rules from server

**Key Responsibilities:**
- API communication (generate, repair, chat, explain endpoints)
- Session tracking and logging
- Guidance rule synchronization

---

### `model_helpers.py`
**Revit Model Data Extraction**

Extracts and summarizes Revit model information for context generation.

**Key Functions:**
- `get_model_summary(doc, uiapp)`: Comprehensive model summary
  - Extracts walls, floors, roofs, doors, windows, rooms
  - Collects level information and per-level counts
  - Calculates KPIs (areas, volumes, averages)
  - Captures active view and selection
  - Summarizes warnings and linked files

**Helper Functions:**
- `_safe_name()`, `_type_name()`, `_pdouble()`: Safe element property access
- `_cap_list()`: List truncation with metadata
- `_ft()`, `_m()`, `_m2()`, `_m3()`: Unit conversions
- `_rf()`, `_rm()`: Rounding utilities
- `_drop_none()`: Dictionary cleanup

**Key Responsibilities:**
- Model data extraction and serialization
- Unit conversion (feet ↔ meters)
- Safe element property access with error handling
- Context generation for AI prompts

---

### `validation.py`
**Code Validation and Sanitization**

Validates and normalizes generated Python code before execution.

**Key Contents:**
- `FORBIDDEN`: List of forbidden patterns (regex)
  - Blocks dangerous imports (`os`, `sys`, `subprocess`, etc.)
  - Prevents file operations, network access, registry access
  - Blocks Revit API misuse (`Level()`, `TaskDialog`, etc.)
  - Prevents code deletion operations

**Key Functions:**
- `validate_code(code_text)`: Checks for forbidden patterns and issues
- `normalize_code(code_text)`: Removes redundant imports

**Key Responsibilities:**
- Security: Prevents dangerous code execution
- Code quality: Ensures code meets size and content requirements
- Sanitization: Removes unnecessary boilerplate

---

### `execution.py`
**Code Execution and Repair Logic**

Executes generated code in a sandboxed environment with automatic error repair.

**Key Functions:**
- `exec_code(code_text, uiapp, preview=False)`: Execute code with transaction management
- `try_run_with_repairs(ui, prompt_text, code_initial, context, outpane, session_id)`: Auto-repair loop
- `regenerate_with_hints(user_prompt, context, reason, tb, session_id)`: Request fresh code on failure

**Helper Functions:**
- `to_ft(m)`: Convert meters to feet
- `get_or_create_level(doc, name, elev_ft)`: Level management
- `get_default_walltype(doc)`: Get default wall type
- `plan_line(x0, y0, x1, y1, level)`: Create horizontal line
- `make_rect_floor(doc, level, x0, y0, x1, y1, floor_type_name)`: Create rectangular floor

**Error Handling:**
- `classify_error_text(txt)`: Categorize error types
- `short_trace(txt)`: Truncate tracebacks
- `short_diff(a, b)`: Generate code diffs
- `error_signature(tb_text)`: Extract error signatures

**Runtime Guards:**
- `_LevelShim`: Prevents direct `Level()` constructor calls
- `TaskDialogShim`: Blocks `TaskDialog.Show()` calls
- `_DocWrapper`: Class-based wrapper to avoid IronPython exec limitations

**Key Responsibilities:**
- Safe code execution with transaction management
- Automatic error detection and repair
- Preview mode (rollback) vs. apply mode
- Runtime API protection

---

### `verification.py`
**Code Verification and Pipeline**

Verifies that executed code produces expected results and manages the full generation pipeline.

**Key Functions:**
- `run_full_pipeline(uiapp, user_prompt, outpane)`: Complete generation → repair → verify cycle
- `model_counts(doc)`: Count elements before/after execution
- `looks_like_creator(code_text)`: Detect if code creates elements
- `infer_targets_from_prompt(text)`: Extract target element types from prompt
- `_expected_length_ft_from_prompt(text)`: Extract expected dimensions
- `_any_floor_area_positive(doc)`: Verify floor creation
- `_has_wall_near_length(doc, target_len_ft, tol_ratio)`: Verify wall dimensions

**Key Responsibilities:**
- End-to-end pipeline orchestration
- Result verification (counts, properties)
- Automatic retry with verification feedback
- Integration of generation, repair, and verification

---

### `ui_chat.py`
**Chat Window UI Component**

Provides a chat interface for discussing the model with the AI assistant.

**Key Class:**
- `ChatWindow(Window)`: WPF window for chat interface

**Key Features:**
- Chat history management
- Model context integration
- ASCII-only text sanitization
- Parent notification callbacks

**Key Responsibilities:**
- User-friendly chat interface
- Conversation persistence
- Model-aware responses

---

### `ui_main.py`
**Main Application Window**

The primary UI window that orchestrates all user interactions.

**Key Class:**
- `CopilotWindow(Window)`: Main application window

**UI Components:**
- **Header**: Title and connection status
- **Input Card**: Prompt input and send button
- **Actions Panel**: 
  - "Create and Apply (Auto-Repair)" button
  - "Generate Script" button
  - "Apply in Revit" button
- **Logs Panel**: Output display for code and messages
- **Model Understanding Panel**:
  - "Model Summary" button
  - "Discuss Model" button (opens chat window)
- **Reasoning Tools Panel**:
  - "Suggest Next Step" button
  - "Explain Steps" button
- **Status Bar**: Connection status, guidance version, document info

**Key Methods:**
- `on_generate()`: Generate code from prompt
- `on_run()`: Execute generated code with repair
- `on_autopipeline()`: Run full pipeline (generate → repair → verify)
- `on_show_context()`: Display model summary
- `on_chat()`: Open chat window
- `on_continue()`: Get next step suggestions
- `on_explain()`: Explain generated code
- `_save_session_safe()` / `_restore_session_safe()`: Session persistence

**Key Responsibilities:**
- Main user interface
- Event handling and user interactions
- Session state management
- Integration of all modules

---

## Module Dependencies

```
script.py
  └── ui_main.py
        ├── config.py
        ├── http_client.py
        ├── model_helpers.py
        ├── validation.py
        ├── execution.py
        ├── verification.py
        └── ui_chat.py
              ├── config.py
              ├── http_client.py
              └── model_helpers.py
```

## Data Flow

1. **User Input** → `ui_main.py` (prompt text)
2. **Context Generation** → `model_helpers.py` (model summary)
3. **Code Generation** → `http_client.py` (API request)
4. **Validation** → `validation.py` (security checks)
5. **Execution** → `execution.py` (run with repair loop)
6. **Verification** → `verification.py` (verify results)
7. **Display** → `ui_main.py` (show results/logs)

## Key Design Patterns

- **Separation of Concerns**: Each module has a single, well-defined responsibility
- **Error Handling**: Comprehensive try/except blocks with graceful degradation
- **Session Management**: Per-process session files for state persistence
- **Security**: Multi-layer validation (pattern matching, runtime guards)
- **IronPython Compatibility**: Class-based wrappers to avoid exec() limitations

## Notes

- All modules use IronPython 2.7 syntax (compatible with pyRevit)
- Text sanitization ensures ASCII-only communication with API
- Transaction management ensures Revit model integrity
- Preview mode allows testing without committing changes

