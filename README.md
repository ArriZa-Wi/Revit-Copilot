# Revit Copilot

An AI copilot for Autodesk Revit. Generates, repairs, and explains Revit API Python code from natural-language prompts, with model-aware context.

This is a personal project exploring how LLMs can drive BIM automation through a chat-style interface inside Revit.

## Repository Layout

This is a monorepo containing three components:

| Folder | Description |
|---|---|
| [`revit-ai-copilot-extension/`](revit-ai-copilot-extension/) | The pyRevit extension that runs inside Revit. Provides the chat UI, sends prompts to the middleware, validates and executes generated code, and reports back results. |
| [`revit-ai-copilot-middleware-api/`](revit-ai-copilot-middleware-api/) | FastAPI service that sits between the extension and OpenAI. Composes prompts, applies project guidance, calls the LLM, and returns generated/repaired code. |
| [`revit-ai-copilot-dummy/`](revit-ai-copilot-dummy/) | Three minimal pyRevit extensions used as scaffolding/prototype references (modal, modeless, and model-less variants). |

## Architecture

```
   Revit + pyRevit                Middleware (FastAPI)            OpenAI
   ┌────────────────┐    HTTP     ┌────────────────────┐   HTTPS  ┌──────────┐
   │  extension UI  │ ─────────►  │  prompt composer   │ ───────► │  GPT-*   │
   │  (ui_main.py)  │             │  + guidance rules  │          │          │
   │  ◄─ generated  │ ◄─────────  │  ◄─ code response  │ ◄─────── │          │
   │     code       │             └────────────────────┘          └──────────┘
   │                │
   │  validates &   │
   │  executes in   │
   │  a Transaction │
   └────────────────┘
```

## Quick Start

See [`SETUP.md`](SETUP.md) for full setup instructions, including how to fill in the API key that this project requires.

The short version:

1. **Middleware** — `cd revit-ai-copilot-middleware-api`, create a `.env` (see `.env.example`), `pip install -r requirements.txt`, then `uvicorn main:app --reload`.
2. **Extension** — copy `revit-ai-copilot-extension/` into your pyRevit extensions folder and reload pyRevit. Make sure Revit is running and the middleware is reachable at the `BASE_URL` configured in `config.py` (default `http://127.0.0.1:8000`).

## Tech Stack

- **Extension**: IronPython 2.7 (pyRevit runtime), WPF for UI
- **Middleware**: Python 3, FastAPI, Pydantic, OpenAI SDK
- **Target**: Autodesk Revit 2024+ via pyRevit

## Status

Working prototype. The extension can drive end-to-end generation, validation, auto-repair, and execution of Revit API code for tasks like creating walls, floors, and levels.

## License

This project is provided as-is for educational and personal use. See [`LICENSE`](LICENSE) if present.
