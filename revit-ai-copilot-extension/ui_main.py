# -*- coding: utf-8 -*-
"""
Main UI window for BIM Copilot.
"""
import json, time, traceback, glob, os, re
from System.Windows import Window, Thickness, HorizontalAlignment, VerticalAlignment, TextWrapping, GridLength, GridUnitType, CornerRadius, FontWeights
from System.Windows.Controls import Grid, TextBox, Button, StackPanel, Orientation, ScrollBarVisibility, RowDefinition, ColumnDefinition, Border, TextBlock, Image, WrapPanel
from System.Windows.Media import Brushes, SolidColorBrush, ColorConverter
from System.Windows.Media.Imaging import BitmapImage, BitmapCacheOption
from System import Uri, Environment
from pyrevit import forms, script
from config import BASE_URL, MAX_REPAIR_ATTEMPTS, SESSION_GLOB, sanitize_text, _session_file, GUIDANCE_VERSION
from http_client import post_json, new_session_id, log_event, refresh_guidance, get_json
from model_helpers import get_model_summary
from validation import validate_code
from execution import try_run_with_repairs
from verification import model_counts, run_full_pipeline
from ui_chat import ChatWindow
import sys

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

        # State
        self.context_cache = None
        self.chat_history = []
        self._restored_prompt = ""
        self._restored_output = ""
        self._restore_session_safe()

        # Refresh guidance
        refresh_guidance()

        # Clean old sessions
        try:
            current = _session_file()
            for old in glob.glob(SESSION_GLOB):
                if os.path.abspath(old) != os.path.abspath(current):
                    os.remove(old)
        except:
            pass

        # ---------- MAIN GRID ----------
        root = Grid()
        root.Margin = Thickness(0)
        self.Content = root
        root.RowDefinitions.Add(RowDefinition())   # header
        root.RowDefinitions.Add(RowDefinition())   # input
        root.RowDefinitions.Add(RowDefinition())   # content
        root.RowDefinitions.Add(RowDefinition())   # footer (status)
        for r in range(4):
            root.RowDefinitions[r].Height = GridLength(0, GridUnitType.Auto) if r != 2 else GridLength(1, GridUnitType.Star)

        # ---------- HEADER ----------
        header = Border()
        header.Background = SolidColorBrush(ColorConverter().ConvertFromString("#FFD54F"))
        header.CornerRadius = CornerRadius(8, 8, 0, 0)
        header.Padding = Thickness(14)
        Grid.SetRow(header, 0)
        root.Children.Add(header)

        hgrid = Grid()
        hgrid.ColumnDefinitions.Add(ColumnDefinition())
        hgrid.ColumnDefinitions.Add(ColumnDefinition())
        header.Child = hgrid

        title = TextBlock()
        title.Text = "BIM Copilot"
        title.FontSize = 20
        title.FontWeight = FontWeights.Bold
        title.Foreground = Brushes.Black
        title.VerticalAlignment = VerticalAlignment.Center
        hgrid.Children.Add(title)

        # TODO: Uncomment if needed
        # connected = TextBlock()
        # connected.Text = "🟢 Connected"
        # connected.Foreground = Brushes.DarkGreen
        # connected.FontWeight = FontWeights.SemiBold
        # connected.HorizontalAlignment = HorizontalAlignment.Right
        # connected.VerticalAlignment = VerticalAlignment.Center
        # Grid.SetColumn(connected, 1)
        # hgrid.Children.Add(connected)

        # ---------- INPUT CARD ----------
        card = Border()
        card.Background = Brushes.White
        card.CornerRadius = CornerRadius(10)
        card.BorderBrush = Brushes.LightGray
        card.BorderThickness = Thickness(1)
        card.Margin = Thickness(18, 12, 18, 12)
        card.Padding = Thickness(12)
        Grid.SetRow(card, 1)
        root.Children.Add(card)

        # StackPanel inside card
        v = StackPanel()
        card.Child = v

        # Input + send button row
        card_grid = Grid()
        card_grid.ColumnDefinitions.Add(ColumnDefinition())
        send_col = ColumnDefinition()
        send_col.Width = GridLength(0, GridUnitType.Auto)
        card_grid.ColumnDefinitions.Add(send_col)
        v.Children.Add(card_grid)

        # Text area
        self.prompt = TextBox()
        self.prompt.TextWrapping = TextWrapping.Wrap
        self.prompt.AcceptsReturn = False
        self.prompt.MinHeight = 40
        self.prompt.FontSize = 14
        self.prompt.Padding = Thickness(10)
        self.prompt.Margin = Thickness(0, 0, 12, 4)
        self.prompt.Text = self._restored_prompt or ""
        Grid.SetColumn(self.prompt, 0)
        card_grid.Children.Add(self.prompt)

        # Send button
        # send = Button()
        # send.Content = "Send"
        # send.Background = SolidColorBrush(ColorConverter().ConvertFromString("#0078D7"))
        # send.Foreground = Brushes.White
        # send.FontWeight = FontWeights.SemiBold
        # send.Padding = Thickness(14, 6, 14, 6)
        # send.MinWidth = 90
        # send.Margin = Thickness(0, 0, 0, 0)
        # Grid.SetColumn(send, 1)
        # card_grid.Children.Add(send)
        # send.Click += self.on_generate

        # Hint text below input
        hint = TextBlock()
        hint.Text = "e.g. Generate column schedule for Level 2, explain beam spacing rules..."
        hint.Foreground = Brushes.Gray
        hint.Margin = Thickness(6, 4, 0, 0)
        hint.FontSize = 12
        v.Children.Add(hint)

        # ---------- CONTENT GRID ----------
        content = Grid()
        Grid.SetRow(content, 2)
        root.Children.Add(content)
        content.ColumnDefinitions.Add(ColumnDefinition())
        content.ColumnDefinitions.Add(ColumnDefinition())

        # LEFT COLUMN (Actions + Logs)
        left = StackPanel()
        left.Margin = Thickness(20, 4, 10, 10)
        Grid.SetColumn(left, 0)
        content.Children.Add(left)

        # Actions card
        act_card = Border()
        act_card.Background = Brushes.White
        act_card.CornerRadius = CornerRadius(10)
        act_card.BorderBrush = Brushes.LightGray
        act_card.BorderThickness = Thickness(1)
        act_card.Padding = Thickness(10)
        act_card.Margin = Thickness(0, 0, 0, 10)
        left.Children.Add(act_card)

        act_stack = StackPanel()
        act_card.Child = act_stack
        t_actions = TextBlock()
        t_actions.Text = "Actions"
        t_actions.FontWeight = FontWeights.Bold
        t_actions.Margin = Thickness(4, 0, 0, 6)
        act_stack.Children.Add(t_actions)

        # Buttons row
        self.btn_autop = Button()
        self.btn_autop.Content = "Create and Apply (Auto-Repair)"
        self.btn_autop.Background = SolidColorBrush(ColorConverter().ConvertFromString("#FFD54F"))
        self.btn_autop.Foreground = Brushes.Black
        self.btn_autop.FontWeight = FontWeights.SemiBold
        self.btn_autop.Margin = Thickness(4)
        self.btn_autop.Padding = Thickness(10)
        act_stack.Children.Add(self.btn_autop)

        row = StackPanel()
        row.Orientation = Orientation.Horizontal
        act_stack.Children.Add(row)

        self.btn_generate = Button()
        self.btn_generate.Content = "Generate Script"
        self.btn_generate.Background = Brushes.Green
        self.btn_generate.Foreground = Brushes.White
        self.btn_generate.Margin = Thickness(4)
        self.btn_generate.Padding = Thickness(10)
        row.Children.Add(self.btn_generate)

        self.btn_run = Button()
        self.btn_run.Content = "Apply in Revit"
        self.btn_run.Background = SolidColorBrush(ColorConverter().ConvertFromString("#3B6BE8"))
        self.btn_run.Foreground = Brushes.White
        self.btn_run.Margin = Thickness(4)
        self.btn_run.Padding = Thickness(10)
        row.Children.Add(self.btn_run)

        # Logs card
        logs_card = Border()
        logs_card.Background = Brushes.White
        logs_card.CornerRadius = CornerRadius(10)
        logs_card.BorderBrush = Brushes.LightGray
        logs_card.BorderThickness = Thickness(1)
        logs_card.Padding = Thickness(10)
        left.Children.Add(logs_card)

        t_logs = TextBlock()
        t_logs.Text = "Logs"
        t_logs.FontWeight = FontWeights.Bold
        logs_stack = StackPanel()
        logs_stack.Children.Add(t_logs)

        self.out = TextBox()
        self.out.TextWrapping = TextWrapping.Wrap
        self.out.AcceptsReturn = True
        self.out.VerticalScrollBarVisibility = ScrollBarVisibility.Auto
        self.out.Background = SolidColorBrush(ColorConverter().ConvertFromString("#FAFAFA"))
        self.out.Foreground = Brushes.Black
        self.out.Text = self._restored_output or "Logs, suggestions, code, and context will appear here"
        self.out.Margin = Thickness(0, 6, 0, 0)
        self.out.Height = 200
        logs_stack.Children.Add(self.out)
        logs_card.Child = logs_stack

        # RIGHT COLUMN (Model Understanding + Reasoning)
        right = StackPanel()
        right.Margin = Thickness(10, 4, 20, 10)
        Grid.SetColumn(right, 1)
        content.Children.Add(right)

        def add_card(title, subtitle=None, accent="#E9F1FF"):
            outer = Border()
            outer.Background = Brushes.White
            outer.CornerRadius = CornerRadius(10)
            outer.BorderBrush = SolidColorBrush(ColorConverter().ConvertFromString("#D9DCE3"))
            outer.BorderThickness = Thickness(1)
            outer.Margin = Thickness(0, 0, 0, 12)

            layout = Grid()
            layout.RowDefinitions.Add(RowDefinition())
            layout.RowDefinitions.Add(RowDefinition())
            outer.Child = layout

            header = Border()
            header.Background = SolidColorBrush(ColorConverter().ConvertFromString(accent))
            header.CornerRadius = CornerRadius(10, 10, 0, 0)
            header.Padding = Thickness(12, 10, 12, 10)
            Grid.SetRow(header, 0)
            layout.Children.Add(header)

            header_stack = StackPanel()
            header_stack.Orientation = Orientation.Vertical
            header.Child = header_stack

            t = TextBlock()
            t.Text = title
            t.FontWeight = FontWeights.Bold
            t.Foreground = Brushes.Black
            header_stack.Children.Add(t)

            if subtitle:
                st = TextBlock()
                st.Text = subtitle
                st.Foreground = SolidColorBrush(ColorConverter().ConvertFromString("#4C5870"))
                st.FontSize = 12
                st.Margin = Thickness(0, 4, 0, 0)
                header_stack.Children.Add(st)

            body = Border()
            body.Background = SolidColorBrush(ColorConverter().ConvertFromString("#FBFCFF"))
            body.CornerRadius = CornerRadius(0, 0, 10, 10)
            body.Padding = Thickness(12, 10, 12, 12)
            Grid.SetRow(body, 1)
            layout.Children.Add(body)

            stack = StackPanel()
            stack.Margin = Thickness(0)
            body.Child = stack
            return outer, stack

        mu_card, mu_stack = add_card("Model Understanding", "Snapshot tools for the current Revit model.")
        mu_intro = TextBlock()
        mu_intro.Text = "Capture a quick summary or open a focused chat about the active model."
        mu_intro.TextWrapping = TextWrapping.Wrap
        mu_intro.Foreground = SolidColorBrush(ColorConverter().ConvertFromString("#4C5870"))
        mu_intro.Margin = Thickness(0, 0, 0, 8)
        mu_stack.Children.Add(mu_intro)

        mu_buttons = WrapPanel()
        mu_buttons.Margin = Thickness(0, 4, 0, 0)
        mu_stack.Children.Add(mu_buttons)

        self.btn_showctx = Button()
        self.btn_showctx.Content = "Model Summary"
        self.btn_showctx.MinWidth = 160
        self.btn_showctx.Margin = Thickness(0, 0, 8, 8)
        self.btn_showctx.Padding = Thickness(12, 8, 12, 8)
        mu_buttons.Children.Add(self.btn_showctx)

        self.btn_chat = Button()
        self.btn_chat.Content = "Discuss Model"
        self.btn_chat.MinWidth = 160
        self.btn_chat.Margin = Thickness(0, 0, 8, 8)
        self.btn_chat.Padding = Thickness(12, 8, 12, 8)
        mu_buttons.Children.Add(self.btn_chat)
        right.Children.Add(mu_card)

        rs_card, rs_stack = add_card("Reasoning Tools", "AI-powered helpers for planning and explanations.")
        rs_intro = TextBlock()
        rs_intro.Text = "Ask for next steps or explanations to stay confident in the automation."
        rs_intro.TextWrapping = TextWrapping.Wrap
        rs_intro.Foreground = SolidColorBrush(ColorConverter().ConvertFromString("#4C5870"))
        rs_intro.Margin = Thickness(0, 0, 0, 8)
        rs_stack.Children.Add(rs_intro)

        rs_buttons = WrapPanel()
        rs_buttons.Margin = Thickness(0, 4, 0, 0)
        rs_stack.Children.Add(rs_buttons)

        self.btn_continue = Button()
        self.btn_continue.Content = "Suggest Next Step"
        self.btn_continue.MinWidth = 160
        self.btn_continue.Margin = Thickness(0, 0, 8, 8)
        self.btn_continue.Padding = Thickness(12, 8, 12, 8)
        rs_buttons.Children.Add(self.btn_continue)

        self.btn_explain = Button()
        self.btn_explain.Content = "Explain Steps"
        self.btn_explain.MinWidth = 160
        self.btn_explain.Margin = Thickness(0, 0, 8, 8)
        self.btn_explain.Padding = Thickness(12, 8, 12, 8)
        rs_buttons.Children.Add(self.btn_explain)
        right.Children.Add(rs_card)

        # Footer / Status bar
        status = Grid()
        status.Margin = Thickness(12, 6, 12, 10)
        status.ColumnDefinitions.Add(ColumnDefinition())
        status.ColumnDefinitions.Add(ColumnDefinition())
        Grid.SetRow(status, 3)
        root.Children.Add(status)

        self.status_left = TextBlock()
        # self.status_left.Text = "🟢 Connected"
        self.status_left.Text = "Custom Footer Left"
        self.status_left.Foreground = Brushes.DarkGreen
        status.Children.Add(self.status_left)

        self.status_right = TextBlock()
        # self.status_right.Text = "Guidance {0} | Document: {1}".format(GUIDANCE_VERSION, self._doc_title_safe())
        self.status_right.Text = "Custom Footer Right"
        self.status_right.Foreground = Brushes.Gray
        self.status_right.HorizontalAlignment = HorizontalAlignment.Right
        Grid.SetColumn(self.status_right, 1)
        status.Children.Add(self.status_right)

        # ---------- WIRE EVENTS ----------
        self.btn_autop.Click += self.on_autopipeline
        self.btn_generate.Click += self.on_generate
        self.btn_run.Click += self.on_run
        self.btn_showctx.Click += self.on_show_context
        self.btn_chat.Click += self.on_chat
        self.btn_continue.Click += self.on_continue
        self.btn_explain.Click += self.on_explain

    # session persistence
    def _save_session_safe(self):
        try:
            with open(_session_file(), "w") as f:
                json.dump({
                    "prompt": self.prompt.Text if self.prompt else "",
                    "output": self.out.Text if self.out else "",
                    "context": self.context_cache or {},
                    "chat_history": list(self.chat_history or []),
                    "ts": int(time.time())
                }, f)
        except:
            pass

    def _restore_session_safe(self):
        try:
            p = _session_file()
            if os.path.exists(p):
                with open(p, "r") as f:
                    data = json.load(f)
                self._restored_prompt = data.get("prompt", "")
                self._restored_output = data.get("output", "")
                self.context_cache = data.get("context", None)
                self.chat_history = data.get("chat_history", []) or []
        except:
            self._restored_prompt = ""
            self._restored_output = ""
            self.chat_history = []

    # helpers
    def _doc_title_safe(self):
        try:
            uidoc = self.uiapp.ActiveUIDocument
            if uidoc and uidoc.Document:
                return getattr(uidoc.Document, "Title", None) or "Untitled.rvt"
        except:
            pass
        return "No Document"


    def _set_busy(self, busy):
        """Enable/disable primary action buttons to prevent job stomping.

        Why:
        - Our ExternalEvent handler uses a single-slot `current_job`.
        - If the user clicks buttons while a pipeline is running, a new job can overwrite
          the pending one before Revit processes it, causing random behavior.

        What we do:
        - Disable the main buttons while autopipeline is running.
        - Re-enable them when the pipeline finishes or errors out.
        """
        try:
            # These buttons exist on this window; guard each in case UI changes later.
            if hasattr(self, "btn_autop") and self.btn_autop: self.btn_autop.IsEnabled = (not busy)
            if hasattr(self, "btn_generate") and self.btn_generate: self.btn_generate.IsEnabled = (not busy)
            if hasattr(self, "btn_run") and self.btn_run: self.btn_run.IsEnabled = (not busy)
            if hasattr(self, "btn_showctx") and self.btn_showctx: self.btn_showctx.IsEnabled = (not busy)
            if hasattr(self, "btn_continue") and self.btn_continue: self.btn_continue.IsEnabled = (not busy)
            if hasattr(self, "btn_explain") and self.btn_explain: self.btn_explain.IsEnabled = (not busy)
        except:
            pass

    def _infer_targets_from_prompt(self, prompt_text):
        """Very lightweight target inference from prompt text.

        Purpose:
        - AutoPipeline needs a guess of "what categories should increase" so verification
          can detect a no-op (e.g., code ran but didn't create anything).

        We keep this local to avoid hard dependencies on verification.py helpers.
        You can replace this with smarter inference later.
        """
        p = (prompt_text or "").lower()
        targets = []

        # Keep naming aligned with model_counts() keys (used by verification).
        if "wall" in p: targets.append("walls")
        if "floor" in p or "slab" in p: targets.append("floors")
        if "door" in p: targets.append("doors")
        if "window" in p: targets.append("windows")
        if "column" in p: targets.append("columns")
        if "beam" in p or "framing" in p: targets.append("framing")
        if "grid" in p: targets.append("grids")

        # de-dup while preserving order
        seen = set()
        out = []
        for t in targets:
            if t not in seen:
                out.append(t)
                seen.add(t)
        return out

    def _expected_length_ft_from_prompt(self, prompt_text):
        """Try to parse an expected wall length (in feet) from prompt text.

        This is optional verification for wall-creation prompts. If the user says
        "create a 25 ft wall", we extract 25.0 and pass it into the ExternalEvent run job,
        where the handler can check if a wall roughly that length exists.

        Returns:
            float or None
        """
        try:
            p = (prompt_text or "").lower()

            # Common patterns:
            #   "25 ft", "25 feet"
            m = re.search(r"(\d+(?:\.\d+)?)\s*(ft|feet)\b", p)
            if m:
                return float(m.group(1))

            # Also accept 25' (feet symbol)
            m = re.search(r"(\d+(?:\.\d+)?)\s*\'", p)
            if m:
                return float(m.group(1))
        except:
            pass
        return None

    def _update_status(self, attempts="0/{0}".format(MAX_REPAIR_ATTEMPTS), doc_title=None, connected=True):
        # self.status_left.Text = "🟢 Connected" if connected else "🔴 Disconnected"
        # self.status_right.Text = "Guidance {0} | Attempts: {1} | Document: {2}".format(
        #     GUIDANCE_VERSION, attempts, doc_title if doc_title else self._doc_title_safe())
        return

    # Chat callback
    def _chat_changed(self, new_history):
        # Called by the ChatWindow whenever the history changes or the window closes
        self.chat_history = list(new_history or [])
        self._save_session_safe()

    # handlers
    def on_chat(self, s, e):
        # Open the chat window modelessly so the main Copilot window stays usable
        self._chat_window = ChatWindow(
            self.uiapp,
            initial_history=self.chat_history,
            on_changed=self._chat_changed
        )
        self._chat_window.Show()
        # Optionally refresh status; currently _update_status() is a no-op
        self._update_status(doc_title=self._doc_title_safe())
        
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


    def on_generate(self, s, e):
        try:
            uidoc = self.uiapp.ActiveUIDocument
            if uidoc is None or uidoc.Document is None:
                self.out.Text = "# No active document."
                return
            
            context = get_model_summary(uidoc.Document, self.uiapp)

            self.context_cache = context
            self.out.Text = "# contacting middleware..."

            payload = {
                "username": self.user_name,
                "customer_id": self.customer_id,
                "machine_name": self.machine_name,
                "environment_metadata": self.get_environment_metadata(),
                "prompt": self.prompt.Text,
                "context": context,
                "lang": "pyrevit",
                "mode": "generate",
                "session_id": self.session_id,
                "target_keys": [],
                # Optional: extra hints for the LLM side (safe to ignore on backend if unused)
                "constraints": {
                    "must_use_transactions": True,
                    "max_lines": 200,
                },
                "expected_outcome": {
                    "targets": [],
                    "checks": {
                        "counts_should_increase": True,
                        "expected_wall_length_ft": None,
                    },
                },
            }

            resp = post_json(BASE_URL + "/compose-and-generate", payload)

            self.action_id = (resp.get("action_id", "") or "").strip()

            code = (resp or {}).get("code", "")
            issues = (resp or {}).get("issues", [])
            header = ("# Issues:\n# - " + "\n# - ".join(issues) + "\n\n") if issues else ""
            self.out.Text = header + (code or "# (no code returned)")
            self._save_session_safe()
            self._update_status(doc_title=self._doc_title_safe())
        except Exception as ex:
            forms.alert("Generate failed:\n\n{0}".format(ex), title="BIM Copilot")

    def on_continue(self, s, e):
        try:
            output = script.get_output()
            output.show()  # forces the panel to open
            print("ON CONTINUE: ")
            uidoc = self.uiapp.ActiveUIDocument
            if uidoc is None or uidoc.Document is None:
                self.out.Text = "# No active document."
                return
            context = get_model_summary(uidoc.Document, self.uiapp)
            self.context_cache = context
            default_prompt = ("Using the current model context (counts, levels, selection), "
                            "propose 3–5 concrete NEXT STEPS that build on what already exists. "
                            "Prefer actions that do not require manual selections. "
                            "Return short, numbered bullets ONLY, **no code**.")
            user_prompt = (self.prompt.Text or "").strip() or default_prompt
            payload = {
                "messages": [{"role": "user", "content": sanitize_text(user_prompt)}],
                "system": "You are a BIM/Revit copilot. Answer with concise numbered bullets, no code, ASCII units.",
                "temperature": 0.2,
                "session_id": new_session_id(),
                "context": context
            }
            self.out.Text = "# contacting middleware (suggestions)…"
            resp = post_json(BASE_URL + "/chat", payload)
            advice = sanitize_text((resp or {}).get("reply", "") or "No suggestion produced.")
            self.out.Text = advice
            self._save_session_safe()
            self._update_status(doc_title=self._doc_title_safe())
        except Exception as ex:
            forms.alert("Suggest Next Step failed:\n\n{0}".format(ex), title="BIM Copilot")

    def on_explain(self, s, e):
        try:
            code = self.out.Text or ""
            if not code.strip():
                self.out.Text = "# Nothing to explain."
                return
            self.out.Text = "# contacting middleware (explain)..."
            resp = post_json(BASE_URL + "/explain", {"code": code, "session_id": new_session_id()})
            self.out.Text = (resp or {}).get("explanation", "") or "# (no explanation returned)"
        except Exception as ex:
            forms.alert("Explain failed:\n\n{0}".format(ex), title="BIM Copilot")

    def on_run(self, s, e):
        """
        Apply button click. Executes the code in self.out.Text with self-healing.
        
        Uses ExternalEvent to run inside a valid Revit API context.
        """
        # Safety fallback: if handler or event isn't available, keep old behavior
        if not self._handler or not self._ext_event:
            try:
                session_id = self.session_id
                uidoc = self.uiapp.ActiveUIDocument
                if uidoc is None or uidoc.Document is None:
                    self.out.Text = "# No active document."
                    return
                context = get_model_summary(uidoc.Document, self.uiapp)
                self.context_cache = context
                code = self.out.Text or ""
                issues = validate_code(code)
                self.out.Text = "# running with self-healing preview (max {0} repairs)...".format(MAX_REPAIR_ATTEMPTS)
                outpane = script.get_output()
                log_event(session_id, "start_manual_run", {"prompt": self.prompt.Text, "issues": issues})
                fixed = try_run_with_repairs(self.uiapp, self.prompt.Text, code, context, outpane, session_id, self.action_id)
                self.out.Text = "# ✅ Applied successfully.\n\n" + fixed
                after = model_counts(uidoc.Document)
                log_event(session_id, "end_success", {"counts_after": after})
                self._save_session_safe()
                self._update_status(doc_title=self._doc_title_safe())
            except Exception as ex:
                script.get_output().print_md("**Run error**:\n\n{0}".format(traceback.format_exc()))
                forms.alert("Run failed:\n\n{0}".format(ex), title="BIM Copilot")
            return

        # Normal path: go through ExternalEvent
        code = self.out.Text or ""
        self.out.Text = "# running with self-healing preview (max {0} repairs)...".format(MAX_REPAIR_ATTEMPTS)
        outpane = script.get_output()
        outpane.show()  # forces the panel to open

        def _after_run(result):
            """
            Callback called by the external handler when execution finishes.
            
            'result' is a dict like:
              {"fixed": "...", "error": "...", "counts_after": {...}}
            """
            error = result.get("error")
            if error:
                self.out.Text = "# ❌ Execution failed:\n\n{0}".format(error)
                return

            fixed = result.get("fixed", "")
            self.out.Text = "# ✅ Applied successfully.\n\n" + fixed
            self._save_session_safe()
            self._update_status(doc_title=self._doc_title_safe())

        # Put the job into the handler and raise the ExternalEvent
        self._handler.current_job = {
            "kind": "run",
            "code": code,
            "prompt": self.prompt.Text,
            "session_id": self.session_id,
            "action_id": getattr(self, "action_id", ""),
            "outpane": outpane,
            "on_completed": _after_run,
        }
        self._ext_event.Raise()

    def on_autopipeline(self, s, e):
        """Create and Apply (Auto-Repair) button.

        GOAL
        ----
        Run the full "generate + apply + repair if needed" pipeline WITHOUT calling
        Revit API directly from this modeless UI event handler.

        WHY
        ---
        - In modeless windows, calling Revit API directly from UI callbacks is not
          guaranteed to be in a valid API context (even for read-only calls).
        - We therefore route ALL Revit API work through ExternalEvent jobs:
            1) show_context: (Revit-side) returns model summary + before counts
            2) run: (Revit-side) applies code and returns after counts + verification flags

        PIPELINE OVERVIEW
        -----------------
        Stage A: ExternalEvent("show_context") -> {summary, counts}
        Stage B: HTTP /compose-and-generate -> {code, action_id}
        Stage C: ExternalEvent("run") -> applies + returns {fixed, counts_after, counts_ok, properties_ok}
        Stage D: If verification fails -> HTTP /repair -> ExternalEvent("run") again (repeat up to N cycles)
        """

        # If ExternalEvent isn't wired (older modal setup), fall back to legacy behavior.
        if not self._handler or not self._ext_event:
            try:
                self.out.Text = "# running full pipeline… (see debug in pyRevit output panel)"
                outpane = script.get_output()

                self.prompt.Text = (self.prompt.Text or "").replace('×', 'x').replace('×', 'x')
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

                self.out.Text = "# ✅ Pipeline completed.\n\n" + (fixed or "")
                self._save_session_safe()
                self._update_status(doc_title=self._doc_title_safe())
            except Exception as ex:
                script.get_output().print_md("**Pipeline error**:\n\n{0}".format(traceback.format_exc()))
                forms.alert("Pipeline failed:\n\n{0}".format(ex), title="BIM Copilot")
            return

        # Modeless-safe path (uses ExternalEvent)
        try:
            self._set_busy(True)

            outpane = script.get_output()
            outpane.show()

            # Normalize prompt
            user_prompt = (self.prompt.Text or "")
            user_prompt = user_prompt.replace('×', 'x').replace('×', 'x')
            self.prompt.Text = user_prompt  # keep UI consistent

            # Lightweight inference for verification goals
            target_keys = self._infer_targets_from_prompt(user_prompt) or []
            expected_length_ft = self._expected_length_ft_from_prompt(user_prompt)

            self.out.Text = "# preparing pipeline (requesting model context)…"

            # We cap verification-repair cycles here (separate from try_run_with_repairs internal attempts)
            max_cycles = 2

            def _after_show_context(result):
                """Stage A callback: called after Revit returns model summary + before counts."""
                result = result or {}
                error = result.get("error")
                if error:
                    self.out.Text = "# ❌ Context read failed:\n\n{0}".format(error)
                    self._set_busy(False)
                    return

                context = result.get("summary") or {}
                before_counts = result.get("counts") or {}

                # Cache context for session persistence / other buttons
                self.context_cache = context
                self._save_session_safe()

                # Best-effort telemetry (do not block)
                try:
                    log_event(self.session_id, "start", {
                        "prompt": user_prompt,
                        "targets": target_keys,
                        "counts_before": before_counts
                    })
                except:
                    pass

                # Stage B: call backend to generate code
                self.out.Text = "# generating code (compose-and-generate)…"

                payload = {
                    "username": self.user_name,
                    "customer_id": self.customer_id,
                    "machine_name": self.machine_name,
                    "environment_metadata": self.get_environment_metadata(),

                    "prompt": user_prompt,
                    "context": context,

                    "lang": "pyrevit",
                    "mode": "generate",
                    "session_id": self.session_id,

                    # helpful signals for backend; safe if backend ignores
                    "target_keys": target_keys,
                    "constraints": {
                        "must_use_transactions": True,
                        "max_lines": 250,
                    },
                    "expected_outcome": {
                        "targets": target_keys,
                        "checks": {
                            "counts_should_increase": True,
                            "expected_wall_length_ft": expected_length_ft,
                        },
                    },
                }

                try:
                    resp = post_json(BASE_URL + "/compose-and-generate", payload) or {}
                except Exception as ex:
                    self.out.Text = "# ❌ Backend error (compose-and-generate):\n\n{0}".format(ex)
                    self._set_busy(False)
                    return

                self.action_id = (resp.get("action_id", "") or "").strip()
                code = (resp.get("code", "") or "").strip()
                issues = resp.get("issues", []) or []

                # Show initial issues (if any) + code so user can see what will be applied
                header = ""
                if issues:
                    header = "# Issues:\n# - " + "\n# - ".join([str(x) for x in issues]) + "\n\n"

                self.out.Text = header + (code or "# (no code returned)")
                self._save_session_safe()

                if not code.strip():
                    self.out.Text = "# ❌ No code returned from backend."
                    self._set_busy(False)
                    return

                def _apply_cycle(code_text, cycle_index):
                    """Stage C/D: Apply code via ExternalEvent, then verify, then optionally repair."""
                    self.out.Text = "# applying (cycle {0}/{1})…".format(cycle_index + 1, max_cycles + 1)

                    def _after_run(run_result):
                        run_result = run_result or {}
                        error2 = run_result.get("error")
                        if error2:
                            self.out.Text = "# ❌ Execution failed:\n\n{0}".format(error2)
                            self._set_busy(False)
                            return

                        fixed = run_result.get("fixed", "") or ""
                        counts_after = run_result.get("counts_after") or {}
                        counts_ok = bool(run_result.get("counts_ok", True))
                        properties_ok = bool(run_result.get("properties_ok", True))

                        # If both checks pass, we consider pipeline successful
                        if counts_ok and properties_ok:
                            self.out.Text = "# ✅ Pipeline completed.\n\n" + fixed
                            self._save_session_safe()
                            self._update_status(doc_title=self._doc_title_safe())
                            self._set_busy(False)
                            return

                        # If we have no cycles left, stop and show diagnostics
                        if cycle_index >= max_cycles:
                            self.out.Text = (
                                "# ❌ Applied but verification failed after {0} repair cycle(s).\n\n"
                                "# counts_ok={1}, properties_ok={2}\n"
                                "# targets={3}\n"
                            ).format(max_cycles, counts_ok, properties_ok, target_keys)
                            self._set_busy(False)
                            return

                        # Stage D: Ask backend to repair based on verification failure
                        self.out.Text = "# verification failed; requesting repair (cycle {0})…".format(cycle_index + 1)

                        verification_info = {
                            "type": "VerificationError",
                            "counts_ok": counts_ok,
                            "properties_ok": properties_ok,
                            "targets": target_keys,
                            "before_counts": before_counts,
                            "after_counts": counts_after,
                            "expected_wall_length_ft": expected_length_ft
                        }

                        try:
                            rep = post_json(BASE_URL + "/repair", {
                                "action_id": self.action_id,
                                "session_id": self.session_id,
                                "lang": "pyrevit",
                                "prompt": user_prompt,
                                "context": context,
                                "code": fixed or code_text,
                                "error": "VerificationError: " + json.dumps(verification_info),
                                "note": "Fix code so it actually creates requested elements and passes verification.",
                                "target_keys": target_keys
                            }) or {}
                        except Exception as ex:
                            self.out.Text = "# ❌ Backend error during repair:\n\n{0}".format(ex)
                            self._set_busy(False)
                            return

                        repaired_code = (rep.get("code", "") or "").strip()
                        if not repaired_code:
                            self.out.Text = "# ❌ Repair returned no code; stopping."
                            self._set_busy(False)
                            return

                        # If repair produced no meaningful change, stop to avoid infinite loops
                        if repaired_code.strip() == (fixed or code_text).strip():
                            self.out.Text = "# ❌ Repair produced no change; stopping."
                            self._set_busy(False)
                            return

                        # Re-apply with the repaired version
                        _apply_cycle(repaired_code, cycle_index + 1)

                    # Schedule Revit-safe run job
                    self._handler.current_job = {
                        "kind": "run",
                        "code": code_text,
                        "prompt": user_prompt,
                        "session_id": self.session_id,
                        "action_id": getattr(self, "action_id", ""),
                        "outpane": outpane,

                        # verification inputs (handler uses these to compute counts_ok/properties_ok)
                        "before_counts": before_counts,
                        "target_keys": target_keys,
                        "expected_length_ft": expected_length_ft,

                        "on_completed": _after_run,
                    }
                    self._ext_event.Raise()

                # Kick off apply cycle 0 with generated code
                _apply_cycle(code, 0)

            # Schedule Stage A: show_context
            self._handler.current_job = {
                "kind": "show_context",
                "on_completed": _after_show_context,
            }
            self._ext_event.Raise()

        except Exception as ex:
            script.get_output().print_md("**Pipeline error**:\n\n{0}".format(traceback.format_exc()))
            forms.alert("Pipeline failed:\n\n{0}".format(ex), title="BIM Copilot")
            self._set_busy(False)


    def on_inspect(self, s, e):
        try:
            self._save_session_safe()
            self.out.Text = "# Session saved for THIS Revit run. Window will hide now.\n# Reopen via 'Open BIM Copilot' (assign KS like 'BC')."
        except:
            pass
        self.Hide()

    def _on_closing(self, sender, e):
        self._save_session_safe()
        pass

    # User identification helpers
    def _get_username(self):
        """Get the current Windows username."""
        try:
            username = Environment.UserName
            return username if username else "Unknown"
        except:
            return "Unknown"

    def _get_customer_id(self):
        """
        Get customer ID from various sources.
        
        Priority:
        1. Environment variable: BIMCOPILOT_CUSTOMER_ID
        2. Environment variable: COMPANY_ID
        3. Generate from username hash
        """
        try:
            # Check for explicit customer ID in environment
            customer_id = os.environ.get("BIMCOPILOT_CUSTOMER_ID")
            if customer_id:
                return customer_id
            
            # Check for company ID
            company_id = os.environ.get("COMPANY_ID")
            if company_id:
                return company_id
            
            # Generate ID from username hash (fallback)
            from http_client import md5
            username = self._get_username()
            hash_id = md5(username)[:8].upper() if md5(username) else "DEFAULT"
            return hash_id
        except:
            return "UNKNOWN"

    def _get_machine_name(self):
        """Get the machine/computer name."""
        try:
            machine_name = Environment.MachineName
            return machine_name if machine_name else "Unknown"
        except:
            return "Unknown"
        
    def get_environment_metadata(self):
        # Revit version
        revit_version = getattr(self.uiapp.Application, "VersionName", None) or getattr(self.uiapp.Application, "VersionNumber", None) or "Unknown"

        # Extension version (set this somewhere in your code/config)
        extension_version = getattr(sys.modules.get("config"), "EXTENSION_VERSION", "0.3.1")

        # Middleware version (example: fetch from API, fallback to constant)
        try:
            from http_client import get_json, BASE_URL
            middleware_version = get_json(BASE_URL + "/version").get("version", "0.8.2")
        except:
            middleware_version = "0.8.2"

        # OS version
        os_version = Environment.OSVersion.VersionString if hasattr(Environment.OSVersion, "VersionString") else str(Environment.OSVersion)

        # Python version
        python_version = sys.version.split()[0]

        # IronPython version (if running under IronPython)
        ironpython_version = sys.version.split()[0] if "IronPython" in sys.version else "N/A"

        return {
            "revit_version": revit_version,
            "extension_version": extension_version,
            "middleware_version": middleware_version,
            "os_version": os_version,
            "python_version": python_version,
            "ironpython_version": ironpython_version
        }
