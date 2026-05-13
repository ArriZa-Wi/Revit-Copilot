# BIM Copilot Middleware API

A FastAPI-based middleware service that integrates OpenAI's GPT-4o-mini model with Revit API code generation, repair, and analysis. This service facilitates intelligent BIM automation by generating, explaining, and fixing Python code for Revit using pyRevit.

## Overview

The BIM Copilot Middleware acts as a bridge between UI clients and OpenAI's language models, providing specialized endpoints for:
- **Code Generation**: Create safe Revit API Python code from natural language prompts
- **Code Explanation**: Understand what existing Revit Python code does
- **Code Repair**: Fix broken code with intelligent error analysis and hints
- **Conversational Chat**: Chat about BIM/Revit topics with context awareness
- **Session Logging**: Track user interactions and events
- **Project Guidance**: Load and apply project-specific BIM guidelines

## Architecture

### Core Components

1. **main.py** - FastAPI application with all endpoints
2. **model_context.py** - PyRevit utilities for extracting Revit model data (walls, floors, roofs, levels)
3. **requirements.txt** - Python dependencies (FastAPI, OpenAI, Pydantic, python-dotenv, etc.)

### Key Features

- **ASCII Sanitization**: Converts Unicode characters to ASCII equivalents for safe client compatibility
- **Safety Validation**: Blocks unsafe imports (os, sys, subprocess, shutil, ctypes, eval, exec)
- **Transaction Enforcement**: Ensures all generated code includes proper Revit Transaction handling
- **Project Guidance System**: JSON-based guidance loading for project-specific rules and standards
- **Session Management**: JSONL-based event logging per session

## API Endpoints

### 1. Code Generation

**POST `/compose-and-generate`**

Generates new Python code for Revit based on a user prompt and model context.

**Request Body:**
```json
{
  "prompt": "Create a wall on Level 1 with 20 feet length",
  "context": {
    "levels": ["Level 1", "Level 2"],
    "counts": {"walls": 45, "floors": 20, "roofs": 5},
    "walls": [...],
    "floors": [...],
    "roofs": [...]
  },
  "lang": "pyrevit",
  "mode": "generate",
  "session_id": "session-123"
}
```

**Parameters:**
- `prompt` (string, required): User's natural language request
- `context` (object, required): Model data snapshot from Revit (levels, element counts, properties)
- `lang` (string, optional): Target language - `"pyrevit"` (default) or `"dynamo"`
- `mode` (string, optional): `"generate"` (default) for new code or `"continue"` for next step
- `session_id` (string, optional): Session identifier for logging

**Response:**
```json
{
  "code": "import clr\nclr.AddReference('RevitAPI')\n...",
  "issues": [],
  "model": "openai:gpt-4o-mini"
}
```

**Response Fields:**
- `code`: Generated Python code (stripped of markdown fences)
- `issues`: List of safety/validation issues detected (empty if safe)
- `model`: LLM model used

**Flow:**
1. Composes comprehensive prompt including rules, model context, and guidance
2. Sends to OpenAI GPT-4o-mini with system role "You write safe, concise Revit API Python code."
3. Strips markdown code fences from response
4. Validates code against safety checks (length, forbidden imports, Transaction requirement)
5. Returns code and any detected issues

---

### 2. Code Explanation

**POST `/explain`**

Explains what existing Revit Python code does in plain English.

**Request Body:**
```json
{
  "code": "with Transaction(doc, 'Create Wall') as t:\n    ...",
  "session_id": "session-123"
}
```

**Parameters:**
- `code` (string, required): Python code to explain
- `session_id` (string, optional): Session identifier for logging

**Response:**
```json
{
  "explanation": "This code creates a new wall on the specified level using the Revit API. It opens a transaction, retrieves the wall type, creates a horizontal line baseline at the level elevation, and uses Wall.Create to instantiate the wall.",
  "model": "openai:gpt-4o-mini"
}
```

**Flow:**
1. Sends code to OpenAI with low temperature (0.1) for precise, factual explanations
2. Returns formatted explanation of functionality

---

### 3. Code Repair

**POST `/repair`**

Fixes broken Revit Python code when execution fails, with intelligent error analysis.

**Request Body:**
```json
{
  "code": "wall = Wall.Create(doc, curve, wall_type.Id, level.Id)",
  "error": "AttributeError: 'NoneType' object has no attribute 'Id'",
  "prompt": "Create a wall on Level 1",
  "context": {...},
  "lang": "pyrevit",
  "note": "Wall type might be missing",
  "session_id": "session-123"
}
```

**Parameters:**
- `code` (string, required): Broken code to repair
- `error` (string, required): Error message or traceback from execution
- `prompt` (string, required): Original user request for context
- `context` (object, required): Model context data
- `lang` (string, optional): `"pyrevit"` (default) or `"dynamo"`
- `note` (string, optional): Additional notes from user/client
- `session_id` (string, optional): Session identifier for logging

**Response:**
```json
{
  "code": "wall_type = get_default_walltype()\nif wall_type:\n    wall = Wall.Create(doc, curve, wall_type.Id, level.Id)",
  "issues": [],
  "model": "openai:gpt-4o-mini"
}
```

**Flow:**
1. Analyzes error message for common patterns (Level not found, Transaction issues, curve problems, etc.)
2. Generates contextual hints based on error type
3. Composes prompt with original code, error, hints, and available helpers
4. Sends to OpenAI with medium temperature (0.2) for creative but safe fixes
5. Validates repaired code against safety checks
6. Returns fixed code and any remaining issues

**Common Repair Hints Generated:**
- "Do not call Level(); use Level.Create(doc, elevation_ft) or fetch existing Level"
- "For Wall.Create, baseline must be horizontal at level elevation"
- "Fetch WallType via FilteredElementCollector"
- "Use Floor.Create with List[CurveLoop]"
- "Avoid starting Transaction if one is already open"

---

### 4. Conversational Chat

**POST `/chat`**

Chat about BIM/Revit topics with optional model context awareness.

**Request Body:**
```json
{
  "messages": [
    {"role": "user", "content": "What is the total wall area on Level 1?"},
    {"role": "assistant", "content": "Based on the model data..."}
  ],
  "system": "You are a friendly BIM/Revit copilot. Chat conversationally.",
  "temperature": 0.3,
  "session_id": "session-123",
  "context": {
    "levels": ["Level 1", "Level 2"],
    "walls": [{"type": "Exterior Wall", "level": "Level 1", "length_ft": 150}],
    ...
  }
}
```

**Parameters:**
- `messages` (array, required): Chat history with role/content pairs
- `system` (string, optional): System prompt (default: "You are a friendly BIM/Revit copilot...")
- `temperature` (float, optional): Randomness 0.0-1.0 (default: 0.3)
- `session_id` (string, optional): Session identifier
- `context` (object, optional): Model data for context-aware responses

**Response:**
```json
{
  "reply": "Based on the model data, Level 1 has 45 walls with an average length of 50 feet...",
  "model": "openai:gpt-4o-mini"
}
```

**Flow:**
1. Builds system prompt with ASCII-only output enforcement and model context (if provided)
2. Sanitizes all message content to ASCII equivalents
3. Sends conversation history to OpenAI
4. Sanitizes response to ASCII
5. Returns conversational reply

---

### 5. Session Logging

**POST `/log/event`**

Log user interactions and events for session tracking.

**Request Body:**
```json
{
  "session_id": "session-123",
  "event": "code_generated",
  "data": {
    "prompt": "Create a wall",
    "code_length": 245,
    "issues_found": 0
  }
}
```

**Parameters:**
- `session_id` (string, required): Unique session identifier
- `event` (string, required): Event type/name
- `data` (object, optional): Associated event metadata

**Response:**
```json
{
  "ok": true
}
```

**Flow:**
1. Creates JSONL file `session-{session_id}.jsonl` in `logs/` directory
2. Appends event with timestamp as JSON line
3. File grows throughout session, one JSON object per line

**Logged Data Format:**
```json
{"ts": 1700000000.123, "event": "code_generated", "data": {...}}
```

---

**POST `/logs/reset`**

Delete all session logs.

**Response:**
```json
{
  "ok": true
}
```

---

**GET `/logs/{sid}`**

Retrieve all logged events for a specific session.

**Parameters:**
- `sid` (string, path): Session ID

**Response:**
```json
{
  "events": [
    {"ts": 1700000000.123, "event": "code_generated", "data": {...}},
    {"ts": 1700000001.456, "event": "code_executed", "data": {...}}
  ]
}
```

---

### 6. Project Guidance

**GET `/guidance`**

Retrieve current project guidance configuration (rules, standards, units).

**Response:**
```json
{
  "guidance": {
    "version": "v1",
    "style": {
      "units": "metric + imperial",
      "ascii_only": true
    },
    "rules": [
      "All exterior walls must be 200mm thick",
      "Floors must use structural decking"
    ],
    "geometry": {
      "dedupe": {
        "walls": true,
        "overlap_tolerance_m": 0.005
      }
    },
    "templates": {...}
  }
}
```

**Flow:**
1. Loads from `guidance/default.json` if exists
2. Falls back to minimal default if file missing
3. Used in all code generation and repair prompts

---

### 7. Health & Status

**GET `/healthz`**

Health check endpoint.

**Response:**
```json
{
  "ok": true,
  "service": "BIM Copilot Middleware"
}
```

---

**GET `/`**

Root endpoint.

**Response:**
```json
{
  "ok": true,
  "service": "BIM Copilot Middleware"
}
```

---

## Data Models

### Request Models

**GenReq** - Code generation request
```python
{
  "prompt": str,              # User's natural language request
  "context": Dict[str, Any],  # Model snapshot
  "lang": str = "pyrevit",    # Target language
  "mode": str = "generate",   # "generate" or "continue"
  "session_id": Optional[str] # Session identifier
}
```

**ExplainReq** - Code explanation request
```python
{
  "code": str,                # Code to explain
  "session_id": Optional[str] # Session identifier
}
```

**RepairReq** - Code repair request
```python
{
  "code": str,                # Broken code
  "error": str,               # Error message
  "prompt": str,              # Original user request
  "context": Dict[str, Any],  # Model snapshot
  "lang": str = "pyrevit",    # Target language
  "note": Optional[str],      # User notes
  "session_id": Optional[str] # Session identifier
}
```

**ChatReq** - Chat request
```python
{
  "messages": List[ChatMessage],          # Chat history
  "system": str = "...",                  # System prompt
  "temperature": float = 0.3,             # LLM temperature
  "session_id": Optional[str],            # Session identifier
  "context": Optional[Dict[str, Any]]     # Optional model context
}
```

**ChatMessage**
```python
{
  "role": str,      # "user", "assistant", "system"
  "content": str    # Message text
}
```

**LogEvent** - Logging event
```python
{
  "session_id": str,                    # Session identifier
  "event": str,                         # Event type
  "data": Optional[Dict[str, Any]]      # Event metadata
}
```

---

## Safety & Validation

### Code Safety Checks

All generated and repaired code is validated against:

1. **Length Check**: Code must be 10-60,000 characters
2. **Forbidden Imports**: Blocks these modules to prevent security issues:
   - `import os`, `import sys`
   - `subprocess`, `shutil.rmtree`, `ctypes`
   - `__import__()`, `eval()`, `exec()`
3. **Transaction Requirement**: All code must contain `Transaction(...)` pattern
4. **ASCII Sanitization**: All outputs converted to ASCII-safe equivalents

### Unicode Character Replacements
- `²` → `^2` (superscript two)
- `³` → `^3` (superscript three)
- `°` → ` deg` (degree)
- `×` → `x` (multiplication)
- `–` / `—` → `-` (dashes)
- Smart quotes → straight quotes
- `•` → `*` (bullet)

---

## Prompt Engineering

### Code Generation Prompt Structure
1. System role declaration
2. Target language specification (pyRevit or Dynamo)
3. Task description (generate vs continue)
4. Model summary (JSON with levels, element counts, properties)
5. User request
6. RULES_BLOCK (transaction safety, naming conventions, unit conversions)
7. Project guidance (version, style, rules, geometry deduplication hints)

### Code Repair Prompt Structure
1. Context: target language, original request, model summary
2. Previous broken code
3. Truncated error message (first 6000 chars)
4. Error-specific repair hints
5. Available helper functions documentation
6. Safety rules and expectations

### Error-Based Repair Hints

The system automatically generates contextual hints based on error patterns:

| Error Pattern | Hint |
|---------------|------|
| "no public constructors" + "level" | Use Level.Create() or fetch existing Level |
| "level 'X' not found" | Create missing level or choose available Level |
| "curve argument is not valid for wall creation" | Baseline must be horizontal at level elevation |
| "wall type not found" | Fetch WallType via FilteredElementCollector |
| "expected ilist[curve]" | Use Floor.Create with List[CurveLoop] |
| "transaction already has started" | Don't start Transaction if one exists |

---

## Model Context (from Revit)

The `context` object contains a snapshot of the Revit model:

```json
{
  "levels": ["Level 1", "Level 2", "Level 3"],
  "counts": {
    "walls": 45,
    "floors": 20,
    "roofs": 5
  },
  "walls": [
    {
      "type": "Exterior Wall",
      "level": "Level 1",
      "length_ft": 120.5
    },
    ...
  ],
  "floors": [
    {
      "type": "Structural Floor",
      "level": "Level 1",
      "area_ft2": 15000
    },
    ...
  ],
  "roofs": [
    {
      "type": "Metal Standing Seam",
      "level": "Roof"
    },
    ...
  ]
}
```

This data is extracted from the Revit document using PyRevit utilities (from `model_context.py`):
- `walls_summary()` - Extracts wall type, level, length
- `floors_summary()` - Extracts floor type, level, area
- `roofs_summary()` - Extracts roof type, level
- `get_model_summary()` - Aggregates all data

---

## Helper Functions Available at Runtime

These utilities may be available in the PyRevit environment:

```python
get_or_create_level(name, elev_ft)    # Get level by name or create if missing
get_default_walltype()                # Fetch default wall type
plan_line(x0, y0, x1, y1, level)      # Create horizontal line at level
make_rect_floor(level, x0, y0, x1, y1) # Create rectangular floor
to_ft(m)                              # Convert meters to feet
```

---

## Setup & Installation

### Prerequisites
- Python 3.8+
- OpenAI API key

### Installation

1. Clone repository:
```bash
git clone <repo-url>
cd revit-ai-copilot-middleware-api
```

2. Create `.env` file with OpenAI API key:
```
OPENAI_API_KEY=sk-...your-key...
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Create guidance directory (optional):
```bash
mkdir -p guidance
```

5. Add `guidance/default.json` (optional):
```json
{
  "version": "v1",
  "style": {"units": "metric + imperial", "ascii_only": true},
  "rules": [...],
  "geometry": {...},
  "templates": {...}
}
```

### Running

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

Server runs at `http://localhost:8000`

---

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| FastAPI | 0.121.1 | Web framework |
| Uvicorn | 0.38.0 | ASGI server |
| OpenAI | 2.7.2 | OpenAI API client |
| Pydantic | 2.12.4 | Request validation |
| python-dotenv | 1.2.1 | Environment variable loading |
| httpx | 0.28.1 | HTTP client |

---

## Example Usage Flow

### 1. User requests code generation

```
Client → POST /compose-and-generate
{
  "prompt": "Create walls to form a 50x50 ft square on Level 1",
  "context": {model data...},
  "lang": "pyrevit"
}
```

### 2. API processes request

- Composes comprehensive prompt with rules, context, guidance
- Calls OpenAI GPT-4o-mini
- Strips markdown fences
- Validates code (safety checks, Transaction requirement)

### 3. Client receives code

```
← Response:
{
  "code": "import clr\nclr.AddReference('RevitAPI')...",
  "issues": [],
  "model": "openai:gpt-4o-mini"
}
```

### 4. Client executes code in PyRevit

If execution fails:

### 5. Client sends code for repair

```
Client → POST /repair
{
  "code": "...broken code...",
  "error": "AttributeError: ...",
  "prompt": "Create walls to form...",
  "context": {model data...}
}
```

### 6. API repairs code

- Analyzes error pattern
- Generates repair hints
- Calls OpenAI with repair prompt
- Returns fixed code

---

## Architecture Diagram

```
┌─────────┐
│  Client │
│(PyRevit)│
└────┬────┘
     │
     │ POST /compose-and-generate, /repair, /chat, etc.
     │ GET /guidance, /logs, /healthz
     │
┌────▼────────────────────────────────┐
│   FastAPI Middleware (main.py)      │
│  ┌──────────────────────────────┐   │
│  │ Endpoint Handlers            │   │
│  ├──────────────────────────────┤   │
│  │ • compose_and_generate()     │   │
│  │ • explain()                  │   │
│  │ • repair()                   │   │
│  │ • chat()                     │   │
│  │ • log_event_endpoint()       │   │
│  └──────────────────────────────┘   │
│               ↓                      │
│  ┌──────────────────────────────┐   │
│  │ Prompt Composers             │   │
│  ├──────────────────────────────┤   │
│  │ • compose_prompt()           │   │
│  │ • compose_repair_prompt()    │   │
│  └──────────────────────────────┘   │
│               ↓                      │
│  ┌──────────────────────────────┐   │
│  │ Safety & Validation          │   │
│  ├──────────────────────────────┤   │
│  │ • basic_safety()             │   │
│  │ • ascii_sanitize()           │   │
│  │ • strip_code_fences()        │   │
│  └──────────────────────────────┘   │
└────┬─────────────────────────────────┘
     │
     │ OpenAI API calls
     │
┌────▼─────────────────┐
│  OpenAI GPT-4o-mini  │
│  generate_code()     │
│  explain_code()      │
│  repair_code()       │
│  chat_openai()       │
└──────────────────────┘
```

---

## Logging

All events logged to `logs/session-{session_id}.jsonl` files.

**Example log entry:**
```json
{"ts": 1700000000.123, "event": "code_generated", "data": {"prompt_length": 500, "code_length": 245, "issues_found": 0}}
```

**Retrieve session logs:**
```bash
GET /logs/session-123
```

---

## Notes

- All code generation uses temperature **0.2** for consistency
- All explanations use temperature **0.1** for accuracy
- Chat uses configurable temperature (default **0.3**)
- Code length must be 10-60,000 characters
- All responses sanitized to ASCII for maximum compatibility
- Project guidance loads from `guidance/default.json` on startup

##
# Logging Implementation Status

## ✅ Implemented Components

### Identification Fields
Core identifiers for tracking and correlating log entries across the system.

### Environment Metadata
Captures system environment information including Revit version, plugin details, and runtime context.

### User Interaction Data
Records user actions, inputs, and interaction patterns within the application.

### Prompt Engineering Layer
Logs prompt construction, templates, and LLM input preparation details.

### BIM Context Snapshot
Captures the current state of BIM elements, selection context, and model information.

### LLM Response Data
Stores responses received from the language model including tokens, completions, and metadata.

---

## 🚧 Yet to Implement

### Code Validation Layer
Generated code, syntax, safety, errors

### Element Diff Snapshot
Tracks changes to BIM elements before and after operations.

---

## ❌ Not Required

### RAG & Retrieval Data
**Reason:** Not applicable to current architecture.

### Execution Data
**Reason:** Redundant with Code Validation Layer functionality.

### Pipeline Timing Metrics
**Reason:** Timestamps already captured across multiple existing components.

### Crash / Freeze Detection
**Reason:** Handled within error monitoring systems.

### Safety / Security Flags
**Reason:** Covered under Code Validation Layer.
- `forbidden_call_detected` will be included in Code Validation Layer

### Middleware Diagnostics
**Reason:** Error handling module within Code Validation Layer will manage this.
- Most errors originate from middleware
- Centralized error handling provides better coverage

### Revit-side Engine Diagnostics
**Reason:** Error handling module within Code Validation Layer will manage this.

### Reliability Metrics
**Reason:** Fields are redundant with data already captured in other components.

### Summary Block
**Reason:** Sufficient data already stored across other components.

---

## 📝 Important Notes

### LLM Memory Limitations
The current logging structure **cannot be used directly for LLM memory** due to:
- High data volume per log entry
- Detailed technical information not relevant for conversational context
- Performance implications of processing verbose logs

**Recommendation:** Implement a separate, condensed memory format specifically for LLM context retention if needed.

---
