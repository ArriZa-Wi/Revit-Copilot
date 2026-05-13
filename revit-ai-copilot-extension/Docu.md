# BIM Copilot – Modeless UI & ExternalEvent Refactor Design

## 1. Context & Problem Statement

### 1.1 Original behavior

The BIM Copilot pyRevit extension originally:

* Opened the main window with **`ShowDialog()`** (modal).
* Kept that modal window open for the whole session.
* Ran all button handlers (Generate, Create & Apply, etc.) while that modal dialog was open.

In that setup, calls like:

* `Transaction(doc, ...)`
* `Wall.Create(...)`
* Any code that modifies the Revit document

were executed while Revit still considered us to be inside a single “external command”. Revit allowed starting transactions in this context, so **Create & Apply** and **Apply** worked.

### 1.2 New requirement: modeless UI

We wanted the main Copilot window and the Chat window to be **modeless** so that:

* Users can keep BIM Copilot open,
* And still interact with Revit (select elements, change views, etc.) without closing the tool.

We changed:

```python
# old
CopilotWindow(__revit__).ShowDialog()

# new
CopilotWindow(__revit__, handler, ext_event).Show()
```

Now the main window is **modeless**.

### 1.3 What went wrong after going modeless

After switching to `.Show()`, we saw errors when running **Create & Apply** such as:

> “Starting a transaction from an external application running outside of API context is not allowed.”

and

> “Modifying is forbidden because the document has no open transaction.”

The logs showed that the AI-generated code was doing normal things like:

```python
t = Transaction(doc, "Create Center Wall")
t.Start()
Wall.Create(doc, baseline, wall_type.Id, level.Id, height, 0.0, False, False)
t.Commit()
```

But Revit now rejected this because, with a **modeless window**, our button handlers run **after the original script has already returned**. From Revit’s perspective:

* The one-shot pyRevit command (that launched the window) is finished.
* The WPF window is now just a .NET UI running “outside” a valid Revit API command.
* Starting transactions from there is **not allowed**.

So:

* **Read-only operations** (like `get_model_summary`) sometimes still work,
* But **transactional operations** (Create & Apply, Apply, etc.) fail with the API context error.

---

## 2. Root Cause (in Revit terms)

**Key idea:** Revit only allows document modifications when your code is running inside a valid **API context**. Typical valid contexts are:

* An external command execute method.
* An **ExternalEvent** handler.

When we used `.ShowDialog()`:

* The pyRevit command didn’t complete until you closed the BIM Copilot window.
* All button clicks were effectively happening while the command was still “live”.
* Transactions were allowed.

After switching to `.Show()`:

* The command returns as soon as the window is shown.
* The WPF window stays open, but:

  * Button handlers run outside any active Revit command.
  * Starting `Transaction(doc, ...)` from there triggers:

    > “Starting a transaction from an external application running outside of API context is not allowed.”

**Conclusion:**
To safely modify the model from a modeless window, we must run Revit operations through an **ExternalEvent** handler that Revit invokes in a valid API context.

---

## 3. Chosen Solution Architecture

### 3.1 Design overview

We chose the standard Revit pattern:

1. **Keep the UI modeless**:

   * Main window (`CopilotWindow`) uses `.Show()`.
   * Chat window (`ChatWindow`) also uses `.Show()`.

2. **Introduce a shared ExternalEvent handler**:

   * Implement `CopilotExternalHandler` (`IExternalEventHandler`).
   * Create one `ExternalEvent` bound to this handler.

3. **Use a job queue pattern**:

   * The UI does **not** call Revit API directly (for model-modifying or heavy read operations).
   * Instead, the UI sets `handler.current_job = {...}` with:

     * `kind`: what to do (`"show_context"`, `"autopipeline"`, etc.)
     * `on_completed`: a callback to update the UI after the operation finishes.
     * Any extra fields needed (`prompt`, `session_id`, etc.).
   * The UI then calls `external_event.Raise()`.

4. **Handler executes jobs inside API context**:

   * Revit calls `CopilotExternalHandler.Execute()` when it’s ready.
   * `Execute()` reads `current_job["kind"]` and dispatches to an internal method:

     * e.g. `_do_show_context(job)` for Model Summary.
   * Inside `_do_...` we are back in a valid Revit API context:

     * Safe to call `get_model_summary`, `Transaction`, `Wall.Create`, etc.
   * When done, handler calls `job["on_completed"](result)` to push the result back to the UI.

5. **UI callback updates UI**:

   * The callback (defined in `CopilotWindow`) updates `self.out.Text`, caches context, saves session, etc.

This gives us:

* Modeless UI,
* All Revit API calls running in a safe context via ExternalEvent,
* A clear separation between:

  * **UI-only / HTTP-only logic**, and
  * **Revit model interaction logic**.

---

## 4. Buttons & Operations: What Needs Refactor

### 4.1 Main window handlers (`ui_main.py`)

Handlers in `CopilotWindow`:

* **Revit operations (must go through ExternalEvent):**

  * `on_show_context` (**Model Summary**) – already refactored.

    * Uses `get_model_summary` (read-only).
  * `on_generate` (**Generate Code**)

    * Reads context via `get_model_summary`.
  * `on_continue` (**Suggest Next Steps**)

    * Reads context via `get_model_summary`.
  * `on_run` (**Apply current code**)

    * Executes user code via `try_run_with_repairs`, which starts transactions.
  * `on_autopipeline` (**Create & Apply / full pipeline**)

    * Calls `run_full_pipeline`, which:

      * Reads model context.
      * Generates code via backend.
      * Executes code via `try_run_with_repairs` (transactions + modifications).

* **Pure UI / middleware only (can stay in UI):**

  * `on_explain`

    * Only sends code to backend for explanation; no Revit API calls.
  * `on_chat`

    * Only opens `ChatWindow`.
  * `on_inspect` (currently unused / internal)

    * Only handles session save/hide in UI.

### 4.2 Chat window handlers (`ui_chat.py`)

Handlers in `ChatWindow`:

* **Revit-related (should eventually go through ExternalEvent):**

  * `on_send`

    * Tries to read context:

      ```python
      uidoc = self.uiapp.ActiveUIDocument
      if uidoc and uidoc.Document:
          ctx = get_model_summary(uidoc.Document, self.uiapp)
      ```
    * Sends chat history + optional context to backend.

* **Pure UI:**

  * `on_clear`

    * Clears chat history and updates transcript UI.

---

## 5. Implementation – Current State

### 5.1 `script.py` – entry point / window launcher

**File:** `script.py`

Current version (after changes):

```python
# -*- coding: utf-8 -*-
"""
BIM Copilot - Main entry point.
This script imports all modules and launches the main UI window.
"""
import clr
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('System')

from Autodesk.Revit.UI import ExternalEvent

# Import all modules
# Note: Most functions are imported by the modules that use them internally.
# We only need to import the main UI class here.
from ui_main import CopilotWindow
from external_handler import CopilotExternalHandler
from pyrevit import forms

# ---------- entry ----------
try:
    # Create one shared handler and ExternalEvent instance
    handler = CopilotExternalHandler(__revit__)
    ext_event = ExternalEvent.Create(handler)

    # Pass handler and ExternalEvent into the main window, and show it modelessly
    CopilotWindow(__revit__, handler, ext_event).Show()
except Exception as ex:
    forms.alert("Copilot failed to open:\n\n{0}".format(ex), title="BIM Copilot")
```

**Key points:**

* We now create:

  * `handler = CopilotExternalHandler(__revit__)`
  * `ext_event = ExternalEvent.Create(handler)`
* We pass both into the main window constructor:

  * `CopilotWindow(__revit__, handler, ext_event).Show()`
* `.Show()` makes the window **modeless**.

---

### 5.2 `external_handler.py` – shared ExternalEvent handler

**File:** `external_handler.py`

Current content:

```python
# -*- coding: utf-8 -*-
"""
ExternalEvent handler for BIM Copilot.

This object lives on the Revit side and executes any work that needs
to touch the Revit model (for now: Model Summary).
"""
import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from Autodesk.Revit.UI import IExternalEventHandler
from model_helpers import get_model_summary


class CopilotExternalHandler(IExternalEventHandler):
    """
    Shared handler used by ExternalEvent.
    Your UI (CopilotWindow / ChatWindow) puts a 'job' into current_job
    and then calls external_event.Raise().

    When Revit is ready, Execute() runs and completes that job.
    """

    def __init__(self, uiapp):
        # Keep a reference to the Revit application object
        self.uiapp = uiapp
        # This will hold a dict like {"kind": "show_context", "on_completed": callback}
        self.current_job = None

    def Execute(self, app):
        """
        Called by Revit when the ExternalEvent is processed.
        """
        job = self.current_job
        # Clear the job so we don't accidentally run it twice
        self.current_job = None

        if not job:
            return

        kind = job.get("kind")

        if kind == "show_context":
            self._do_show_context(job)
        # Later we can add:
        # elif kind == "generate": ...
        # elif kind == "run": ...
        # elif kind == "autopipeline": ...
        # etc.

    def _do_show_context(self, job):
        """
        Read the current model context and pass it back to the UI through
        the 'on_completed' callback in the job dict.
        """
        try:
            uidoc = self.uiapp.ActiveUIDocument
            if uidoc is None or uidoc.Document is None:
                result = {"error": "No active Revit document is open."}
            else:
                summary = get_model_summary(uidoc.Document, self.uiapp)
                result = {"summary": summary}
        except Exception as ex:
            # If anything fails, return the error text
            result = {"error": str(ex)}

        # Call the callback from the UI, if one was provided
        callback = job.get("on_completed")
        if callable(callback):
            callback(result)

    def GetName(self):
        # Revit uses this for identification
        return "BIM Copilot External Handler"
```

**Important design details:**

* `current_job` is a single “slot” that the UI fills before raising the event.
* `kind` identifies what we’re asking the handler to do.
* For now we only implement `"show_context"`.
* For Create & Apply, Generate, Run, etc., we’ll add additional kinds and helper methods – see **Section 6**.

---

### 5.3 `ui_main.py` – main window constructor

**File:** `ui_main.py`

Relevant part of `CopilotWindow`:

```python
class CopilotWindow(Window):
    def __init__(self, uiapp, handler=None, external_event=None):
        Window.__init__(self)
        self.uiapp = uiapp

        # Store the external handler and event (may be None if not wired)
        self._handler = handler
        self._ext_event = external_event

        self.Title = "BIM Copilot"
        self.Width = 940
        self.Height = 720
        self.Background = Brushes.White
        self.Margin = Thickness(0)

        # Create a session ID per window
        self.session_id = new_session_id()  # one per window

        # Get user details
        self.user_name = self._get_username()
        self.customer_id = self._get_customer_id()
        self.machine_name = self._get_machine_name()

        # ... rest of layout / setup code ...
```

**What changed vs. old version:**

* `__init__` now takes `handler` and `external_event` arguments.
* We store them as:

  * `self._handler`
  * `self._ext_event`
* Everything else (layout, controls, etc.) remains the same.

---

### 5.4 `ui_main.py` – Model Summary button using ExternalEvent

**File:** `ui_main.py`

Current `on_show_context` implementation:

```python
    def on_show_context(self, s, e):
        """
        Model Summary button click.

        Instead of reading the model directly here, we schedule a job on the
        external handler and ask Revit to run it.
        """
        # Safety fallback: if handler or event isn't available, keep old behavior
        if not self._handler or not self._ext_event:
            try:
                uidoc = self.uiapp.ActiveUIDocument
                if uidoc is None or uidoc.Document is None:
                    self.out.Text = "# No active document."
                    return
                summary = get_model_summary(uidoc.Document, self.uiapp)
                self.context_cache = summary
                self.out.Text = json.dumps(summary, indent=2)
                self._save_session_safe()
                self._update_status(doc_title=self._doc_title_safe())
                log_event(new_session_id(), "context_snapshot", {"context": summary})
            except Exception as ex:
                forms.alert("Context failed:\n\n{0}".format(ex), title="BIM Copilot")
            return

        # Normal path: go through ExternalEvent
        self.out.Text = "# Collecting model summary from Revit...\n"

        def _after_show_context(result):
            """
            Callback called by the external handler when it finishes.

            'result' is a dict like:
              {"summary": {...}} or {"error": "message"}.
            """
            error = result.get("error")
            if error:
                self.out.Text = "# Error getting model summary:\n# {0}".format(error)
                return

            summary = result.get("summary")
            self.context_cache = summary
            self.out.Text = json.dumps(summary or {}, indent=2)
            self._save_session_safe()
            self._update_status(doc_title=self._doc_title_safe())

            # Log snapshot like before (ignore errors from logging)
            try:
                log_event(new_session_id(), "context_snapshot", {"context": summary})
            except:
                pass

        # Put the job into the handler and raise the ExternalEvent
        self._handler.current_job = {
            "kind": "show_context",
            "on_completed": _after_show_context,
        }
        self._ext_event.Raise()
```

**How it works:**

1. **Fallback path**
   If for some reason the handler or event isn’t available (e.g., misconfigured), we use the original direct logic:

   * Read `ActiveUIDocument`.
   * Call `get_model_summary` directly.
   * Dump JSON to `self.out.Text`.
   * Log snapshot.

2. **Normal path (ExternalEvent)**
   When `_handler` and `_ext_event` are present:

   * Set a status message: `"# Collecting model summary from Revit..."`.
   * Define an inner callback `_after_show_context(result)` that:

     * Shows an error if `result["error"]` is set.
     * Otherwise updates:

       * `self.context_cache`
       * `self.out.Text` with `json.dumps(summary, indent=2)`
       * Saves session and logs context snapshot.
   * Set:

     ```python
     self._handler.current_job = {
         "kind": "show_context",
         "on_completed": _after_show_context,
     }
     ```
   * Call `self._ext_event.Raise()`.

3. **Handler side**

   * `CopilotExternalHandler.Execute` sees `kind == "show_context"` and calls `_do_show_context(job)`.
   * `_do_show_context` reads `get_model_summary`, builds `result`, and calls the callback with `result`.

This is the **“skeleton pattern”** we’ll reuse for other buttons.

---

## 6. How to Refactor Other Buttons (Pattern)

Your coworker will mainly need to apply the ExternalEvent pattern to:

* `on_autopipeline` (**Create & Apply**)
* `on_run` (**Apply**)
* `on_generate` (**Generate**)
* `on_continue` (**Suggest Next Steps**)
* `ChatWindow.on_send` (**Send / Ask Copilot**, when it needs Revit context)

and any future buttons that read or modify the Revit model (like a **Logger** that pulls live context from Revit).

### 6.1 General pattern

For each button that touches Revit:

1. **In the UI handler:**

   * Don’t call Revit API helpers directly.
   * Instead:

     * Gather simple inputs from UI (`prompt`, flags, etc.).
     * Define a callback function that updates the UI when the job finishes.
     * Set `self._handler.current_job = {...}` including:

       * `"kind"`: a string like `"autopipeline"`, `"run"`, `"generate"`, etc.
       * `"on_completed"`: the callback.
       * Any extra fields the handler needs: `prompt`, `session_id`, etc.
     * Call `self._ext_event.Raise()`.

2. **In `CopilotExternalHandler.Execute`:**

   * Add a branch for that kind:

     ```python
     if kind == "autopipeline":
         self._do_autopipeline(job)
     elif kind == "run":
         self._do_run(job)
     elif kind == "generate":
         self._do_generate(job)
     # ...
     ```

3. **Implement `_do_<kind>` method:**

   * Use `self.uiapp.ActiveUIDocument` and Revit API normally inside this method.
   * Call into existing helpers where appropriate:

     * `run_full_pipeline(...)` (for Create & Apply).
     * `try_run_with_repairs(...)` (for Apply).
     * `get_model_summary(...)` (for Generate / Continue / Chat).
   * Build a `result` dict with whatever the UI needs (e.g. `{"fixed_code": ..., "error": ...}`).
   * Invoke `job["on_completed"](result)` if provided.

### 6.2 Example: suggested refactor for `on_autopipeline`

**Current handler in `ui_main.py` (simplified):**

```python
def on_autopipeline(self, s, e):
    try:
        self.out.Text = "# running full pipeline… (see debug in pyRevit output panel)"
        outpane = script.get_output()

        self.prompt.Text = self.prompt.Text.replace('×', 'x').replace('×', 'x')
        fixed = run_full_pipeline(
            self.uiapp,
            self.prompt.Text,
            outpane,
            self.session_id,
            self.user_name,
            self.customer_id,
            self.machine_name,
            self.get_environment_metadata()
        )
        self.out.Text = "# ✅ Pipeline completed.\n\n" + fixed
        self._save_session_safe()
        self._update_status(doc_title=self._doc_title_safe())
    except Exception as ex:
        script.get_output().print_md("**Pipeline error**:\n\n{0}".format(traceback.format_exc()))
        forms.alert("Pipeline failed:\n\n{0}".format(ex), title="BIM Copilot")
```

**Refactor idea using ExternalEvent:**

* UI side (in `CopilotWindow`):

  ```python
  def on_autopipeline(self, s, e):
      if not self._handler or not self._ext_event:
          # Optional: keep old behavior as fallback
          forms.alert("External handler not available.", title="BIM Copilot")
          return

      self.out.Text = "# running full pipeline… (see debug in pyRevit output panel)"
      outpane = script.get_output()

      prompt_text = (self.prompt.Text or "").replace('×', 'x')

      def _after_autopipeline(result):
          error = result.get("error")
          if error:
              self.out.Text = "# ❌ Pipeline failed:\n\n{0}".format(error)
              return
          fixed = result.get("fixed", "")
          self.out.Text = "# ✅ Pipeline completed.\n\n" + fixed
          self._save_session_safe()
          self._update_status(doc_title=self._doc_title_safe())

      self._handler.current_job = {
          "kind": "autopipeline",
          "prompt": prompt_text,
          "session_id": self.session_id,
          "user_name": self.user_name,
          "customer_id": self.customer_id,
          "machine_name": self.machine_name,
          "env_metadata": self.get_environment_metadata(),
          "outpane": outpane,
          "on_completed": _after_autopipeline,
      }
      self._ext_event.Raise()
  ```

* Handler side (in `CopilotExternalHandler`):

  ```python
  from verification import run_full_pipeline  # at top of external_handler.py

  def Execute(self, app):
      job = self.current_job
      self.current_job = None
      if not job:
          return

      kind = job.get("kind")

      if kind == "show_context":
          self._do_show_context(job)
      elif kind == "autopipeline":
          self._do_autopipeline(job)
      # ... other kinds ...

  def _do_autopipeline(self, job):
      try:
          prompt = job.get("prompt") or ""
          session_id = job.get("session_id")
          user_name = job.get("user_name")
          customer_id = job.get("customer_id")
          machine_name = job.get("machine_name")
          env_metadata = job.get("env_metadata") or {}
          outpane = job.get("outpane")

          # Run the existing pipeline helper inside valid API context
          fixed = run_full_pipeline(
              self.uiapp,
              prompt,
              outpane,
              session_id,
              user_name,
              customer_id,
              machine_name,
              env_metadata
          )

          result = {"fixed": fixed}
      except Exception as ex:
          result = {"error": str(ex)}

      cb = job.get("on_completed")
      if callable(cb):
          cb(result)
  ```

This moves **all the Revit-touching work** for Create & Apply into the handler – exactly what Revit expects for modeless tools.

### 6.3 Button inventory (what needs refactor vs what doesn’t)

This is the concrete list your coworker can use.

#### 6.3.1 Main BIM Copilot window (`CopilotWindow`)

**Buttons that *must* be refactored (Revit API operations)**

These either:

* Directly call Revit API helpers (`Transaction`, element creation, etc.), **or**
* Call helper functions that do so internally (e.g. `run_full_pipeline`, `try_run_with_repairs`, `get_model_summary`).

They should all follow the **ExternalEvent job + callback pattern**.

* **“Model Summary”**
  *Handler:* `on_show_context`
  *Current status:* ✅ Already refactored to use `CopilotExternalHandler` with `kind = "show_context"`.
  *Reason:* Calls `get_model_summary`, which reads the active document via Revit API.

* **“Generate” / “Generate Code”**
  *Handler:* `on_generate`
  *Reason:* Uses `get_model_summary` to build context before calling the backend. That read of the Revit model must happen inside an ExternalEvent handler (e.g. `kind = "generate"`).

* **“Continue” / “Suggest Next Steps”**
  *Handler:* `on_continue`
  *Reason:* Same as Generate – it needs model context from Revit. Reading the model must happen via ExternalEvent (e.g. `kind = "continue"`).

* **“Apply”**
  *Handler:* `on_run`
  *Reason:* Calls `try_run_with_repairs` (or similar) to execute user/AI code, which opens Revit `Transaction`s and modifies the document. All of that must run in the ExternalEvent handler (e.g. `_do_run` with `kind = "run"`).

* **“Create & Apply” / “Create + Apply” / “Run Full Pipeline”**
  *Handler:* `on_autopipeline`
  *Reason:* Calls `run_full_pipeline`, which:

  * Reads model context.
  * Generates code via backend.
  * Executes code (transactions + modifications).
    All three steps must be executed inside the ExternalEvent handler (e.g. `_do_autopipeline` with `kind = "autopipeline"`).

* **Any future button that fetches live Revit data (e.g. a “Logger” button)**
  *Example handler name:* `on_logger` (not in current code, but discussed in design)
  *Reason:* If it gathers JSON context directly from the Revit model (elements, selection, views, parameters, etc.), that data collection must happen in the ExternalEvent handler (e.g. `kind = "logger"`).

**Buttons that *do not* need refactor (pure UI / backend only)**

These do *not* touch `ActiveUIDocument`, `Document`, or Revit API types. They only operate on:

* In-memory UI state,
* Chat history,
* HTTP requests to the FastAPI backend.

They can stay as normal WPF click handlers.

* **“Explain” / “Explain Code”**
  *Handler:* `on_explain`
  *Reason:* Takes the code in the output box and sends it to the backend for explanation. No Revit API calls.

* **“Chat” / “Open Chat”**
  *Handler:* `on_chat`
  *Reason:* Only opens the `ChatWindow` (another WPF window). No Revit API calls.

* **“Inspect”** (if visible / used)
  *Handler:* `on_inspect`
  *Reason:* Handles inspection/saving of session data on the UI side. As long as it doesn’t touch the Revit document, it does not need the ExternalEvent pattern.

* **Other purely visual / config buttons**
  *Examples:* Settings, About, Help, Toggle Panels, etc.
  *Reason:* Anything that only changes window layout, toggles options, or shows dialogs without touching the model can stay as-is.

#### 6.3.2 Chat window (`ChatWindow`)

**Buttons that *should* eventually use ExternalEvent**

* **“Send” / “Ask Copilot”**
  *Handler:* `on_send`
  *Reason:* In the current implementation, it tries to read context like:

  ```python
  uidoc = self.uiapp.ActiveUIDocument
  if uidoc and uidoc.Document:
      ctx = get_model_summary(uidoc.Document, self.uiapp)
  ```

  That `get_model_summary` call must be moved into an ExternalEvent job, exactly like `on_show_context` in the main window. The handler would become something like `kind = "chat_context"` (or reuse `"show_context"` with an extra flag to indicate the result is for Chat).

**Buttons that *do not* need refactor**

* **“Clear” / “Clear Chat”**
  *Handler:* `on_clear`
  *Reason:* Only manipulates in-memory chat history and updates the chat transcript in the UI. No Revit API calls.

---

## 7. Backend reminder (for coworker)

Several operations (Generate, Create & Apply, Chat, etc.) rely on the local FastAPI backend.

* The extension currently attempts to connect to:

  * `http://127.0.0.1:8000/...`
* When that server is not running, you will see errors like:

  > “No connection could be made because the target machine actively refused it. [::ffff:127.0.0.1]:8000”

To start the backend (typical FastAPI pattern):

```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Adjust `main:app` if the FastAPI app is in a different module/variable.

---

## 8. Summary for Your Coworker

* **Goal**: Keep BIM Copilot windows modeless while safely reading/modifying the Revit model.
* **Problem**: With `.Show()`, button handlers run outside a valid Revit API context. Starting `Transaction(doc, ...)` from there causes:

  > “Starting a transaction from an external application running outside of API context is not allowed.”
* **Solution**:

  * Introduce `CopilotExternalHandler` implementing `IExternalEventHandler`.
  * Create a single `ExternalEvent` in `script.py` and pass it into `CopilotWindow`.
  * Have the UI scheduling “jobs” into `handler.current_job` and calling `ext_event.Raise()`.
  * Execute all Revit operations (context builds, transactions, code execution) inside `CopilotExternalHandler.Execute`, then call back into the UI with results.
* **Current status**:

  * Main window and Chat window are already modeless.
  * `CopilotWindow` constructor is updated to accept `handler` and `external_event`.
  * `external_handler.py` is implemented with `kind == "show_context"` to support Model Summary via ExternalEvent.
  * `on_show_context` is fully refactored to use this pattern.
* **Next steps (for coworker)**:

  * Apply the same pattern to:

    * `on_autopipeline` (Create & Apply / full pipeline),
    * `on_run` (Apply),
    * `on_generate`,
    * `on_continue`,
    * and optionally `ChatWindow.on_send`.
  * Ensure all transactions and model modifications happen only inside `CopilotExternalHandler`.
