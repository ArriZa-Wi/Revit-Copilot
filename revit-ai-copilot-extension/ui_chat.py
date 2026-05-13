# -*- coding: utf-8 -*-
"""
Styled Chat window UI component for model discussion using WPF.
"""
from System.Windows import Window, Thickness, HorizontalAlignment, VerticalAlignment, TextWrapping, GridLength, GridUnitType, WindowStartupLocation
from System.Windows.Controls import Grid, TextBox, Button, StackPanel, Orientation, ScrollBarVisibility, RowDefinition, TextBlock, ScrollViewer
from System.Windows.Media import Brushes, SolidColorBrush
from System.Windows import FontWeights
from config import sanitize_text, BASE_URL
from http_client import post_json, new_session_id
from model_helpers import get_model_summary


class ChatWindow(Window):
    def __init__(self, uiapp, initial_history=None, on_changed=None):
        Window.__init__(self)
        self.uiapp = uiapp
        self.Title = "BIM Copilot — Discuss Model"
        self.Width = 820
        self.Height = 600
        self.WindowStartupLocation = WindowStartupLocation.CenterScreen
        self.history = list(initial_history or [])
        self._on_changed = on_changed

        root = Grid()
        root.Margin = Thickness(10)
        self.Content = root

        # rows: header, transcript, input
        r_header = RowDefinition(); r_header.Height = GridLength(0, GridUnitType.Auto)
        r_mid = RowDefinition(); r_mid.Height = GridLength(1, GridUnitType.Star)
        r_input = RowDefinition(); r_input.Height = GridLength(0, GridUnitType.Auto)
        root.RowDefinitions.Add(r_header)
        root.RowDefinitions.Add(r_mid)
        root.RowDefinitions.Add(r_input)

        # Header
        header = StackPanel(); header.Orientation = Orientation.Horizontal; header.VerticalAlignment = VerticalAlignment.Center
        Grid.SetRow(header, 0)
        root.Children.Add(header)

        # title block
        titleBlock = StackPanel(); titleBlock.Orientation = Orientation.Vertical; titleBlock.Margin = Thickness(8, 0, 0, 0)
        t = TextBlock(); t.Text = "BIM Copilot"; t.FontSize = 18; t.FontWeight = FontWeights.Bold; t.Foreground = Brushes.DimGray
        s = TextBlock(); s.Text = "Discuss your model with the Revit copilot"; s.FontSize = 11; s.Foreground = Brushes.Gray
        titleBlock.Children.Add(t); titleBlock.Children.Add(s)
        header.Children.Add(titleBlock)

        # spacer
        spacer = TextBlock(); spacer.Text = ""; spacer.Width = 24
        header.Children.Add(spacer)

        # right side: status placeholder
        status = TextBlock(); status.Text = "Connected"; status.HorizontalAlignment = HorizontalAlignment.Right; status.Margin = Thickness(12,0,0,0); status.Foreground = Brushes.Green
        header.Children.Add(status)

        # Transcript area (scrollable panel of messages)
        self._scroll = ScrollViewer(); self._scroll.VerticalScrollBarVisibility = ScrollBarVisibility.Auto
        Grid.SetRow(self._scroll, 1)
        root.Children.Add(self._scroll)

        self._transcript_panel = StackPanel(); self._transcript_panel.Orientation = Orientation.Vertical
        self._transcript_panel.Margin = Thickness(6)
        self._scroll.Content = self._transcript_panel

        # Input row
        input_row = StackPanel(); input_row.Orientation = Orientation.Horizontal; input_row.HorizontalAlignment = HorizontalAlignment.Stretch; input_row.Margin = Thickness(0,8,0,0)
        Grid.SetRow(input_row, 2)
        root.Children.Add(input_row)

        self.input = TextBox(); self.input.Width = 620; self.input.Height = 80; self.input.TextWrapping = TextWrapping.Wrap; self.input.AcceptsReturn = True
        self.input.Margin = Thickness(0,0,8,0)
        input_row.Children.Add(self.input)

        buttons = StackPanel(); buttons.Orientation = Orientation.Vertical; buttons.VerticalAlignment = VerticalAlignment.Top
        btn_send = Button(); btn_send.Content = "Send"; btn_send.Width = 100; btn_send.Margin = Thickness(0,0,0,6); btn_send.Background = SolidColorBrush(Brushes.SteelBlue.Color)
        btn_send.Foreground = Brushes.White; btn_send.Click += self.on_send
        buttons.Children.Add(btn_send)

        btn_clear = Button(); btn_clear.Content = "Clear"; btn_clear.Width = 100; btn_clear.Click += self.on_clear
        buttons.Children.Add(btn_clear)
        input_row.Children.Add(buttons)

        # populate history
        for msg in self.history:
            who = "You" if msg.get("role") == "user" else "Assistant"
            self._append(who, msg.get("content", ""))

        self.Closing += self._on_closing

    def get_history(self):
        return list(self.history or [])

    def _notify_parent(self):
        if callable(self._on_changed):
            try:
                self._on_changed(self.get_history())
            except:
                pass

    def on_clear(self, s, e):
        self.history = []
        self._transcript_panel.Children.Clear()
        self._notify_parent()

    def on_send(self, s, e):
        text_raw = (self.input.Text or "").strip()
        text = sanitize_text(text_raw)
        if not text:
            return
        self._append("You", text)
        self.history.append({"role": "user", "content": text})
        self.input.Text = ""
        self._notify_parent()

        ctx = None
        try:
            uidoc = self.uiapp.ActiveUIDocument
            if uidoc and uidoc.Document:
                ctx = get_model_summary(uidoc.Document, self.uiapp)
        except:
            ctx = None

        try:
            hist = [{"role": h["role"], "content": sanitize_text(h.get("content", ""))} for h in self.history]
            payload = {
                "messages": hist,
                "system": "You are a friendly BIM/Revit copilot. Be concise and use ASCII-only units.",
                "temperature": 0.3,
                "session_id": new_session_id(),
                "context": ctx
            }
            resp = post_json(BASE_URL + "/chat", payload)
            reply = sanitize_text((resp or {}).get("reply", ""))
            self.history.append({"role": "assistant", "content": reply})
            self._append("Assistant", reply)
            self._notify_parent()
        except Exception as ex:
            self._append("System", "Chat failed: {0}".format(ex))
            self._notify_parent()

    def _append(self, who, msg):
        # message bubble like TextBlock
        tb = TextBlock()
        prefix = who + ": "
        tb.Text = prefix + msg
        tb.TextWrapping = TextWrapping.Wrap
        tb.Margin = Thickness(4, 6, 4, 6)
        tb.Padding = Thickness(8)
        if who == "You":
            tb.Background = SolidColorBrush(Brushes.LightSteelBlue.Color)
            tb.HorizontalAlignment = HorizontalAlignment.Right
        elif who == "Assistant":
            tb.Background = SolidColorBrush(Brushes.WhiteSmoke.Color)
            tb.HorizontalAlignment = HorizontalAlignment.Left
        else:
            tb.Background = SolidColorBrush(Brushes.LightYellow.Color)
            tb.HorizontalAlignment = HorizontalAlignment.Center
        self._transcript_panel.Children.Add(tb)
        # scroll to bottom
        try:
            self._scroll.ScrollToEnd()
        except:
            pass

    def _on_closing(self, sender, e):
        self._notify_parent()

