import tkinter as tk
import threading
from config import UI_WIDTH, UI_HEIGHT, UI_POSITION, UI_ALPHA, UI_TOPMOST

class InterviewUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("AI Interview Assistant")
        self.root.geometry(f"{UI_WIDTH}x{UI_HEIGHT}+{UI_POSITION[0]}+{UI_POSITION[1]}")
        
        # Make window always on top
        if UI_TOPMOST:
            self.root.attributes('-topmost', True)
        
        # Make window semi-transparent
        self.root.attributes('-alpha', UI_ALPHA)

        # Main Text Area
        self.text_area = tk.Text(
            self.root, 
            wrap='word', 
            font=('Segoe UI', 14),
            bg='#2b2b2b',
            fg='#f0f0f0',
            insertbackground='white'
        )
        self.text_area.pack(fill='both', expand=True, padx=10, pady=10)

        # Status Bar
        self.status_bar = tk.Label(
            self.root, 
            text="Status: Idle", 
            anchor='w', 
            font=('Segoe UI', 10),
            bg='#3c3c3c',
            fg='white'
        )
        self.status_bar.pack(fill='x', side='bottom')

        # Buttons
        btn_frame = tk.Frame(self.root, bg='#3c3c3c')
        btn_frame.pack(side='bottom', fill='x')
        
        self.btn_toggle = tk.Button(
            btn_frame, 
            text="Start/Stop Listening (F9)", 
            command=self._toggle_listening,
            font=('Segoe UI', 10),
            bg='#0078d7',
            fg='white'
        )
        self.btn_toggle.pack(side='left', padx=5, pady=5)

        self.btn_snip = tk.Button(
            btn_frame, 
            text="Snip Screen (F10)", 
            command=self._trigger_snip,
            font=('Segoe UI', 10),
            bg='#0078d7',
            fg='white'
        )
        self.btn_snip.pack(side='left', padx=5, pady=5)

        self.btn_clear = tk.Button(
            btn_frame, 
            text="Clear Context (F11)", 
            command=self._clear_context,
            font=('Segoe UI', 10),
            bg='#0078d7',
            fg='white'
        )
        self.btn_clear.pack(side='left', padx=5, pady=5)

        # Make the window draggable
        self._drag_offset = None
        self.root.bind('<Button-1>', self._start_drag)
        self.root.bind('<B1-Motion>', self._on_drag)

        # Callbacks (set by main.py)
        self.on_toggle_listening = None
        self.on_trigger_snip = None
        self.on_clear_context = None

    def _start_drag(self, event):
        self._drag_offset = (event.x, event.y)

    def _on_drag(self, event):
        if self._drag_offset:
            x = self.root.winfo_x() + event.x - self._drag_offset[0]
            y = self.root.winfo_y() + event.y - self._drag_offset[1]
            self.root.geometry(f"+{x}+{y}")

    def _toggle_listening(self):
        if self.on_toggle_listening:
            self.on_toggle_listening()

    def _trigger_snip(self):
        if self.on_trigger_snip:
            self.on_trigger_snip()

    def _clear_context(self):
        if self.on_clear_context:
            self.on_clear_context()

    def update_status(self, status_text):
        """Thread-safe status update."""
        def _update():
            self.status_bar.config(text=f"Status: {status_text}")
        self.root.after(0, _update)

    def append_answer(self, question, answer, context_text=""):
        """Thread-safe append of Q&A to the text area."""
        def _update():
            self.text_area.insert(tk.END, f"\n🎤 Interviewer: {question}\n\n")
            if context_text:
                self.text_area.insert(tk.END, f"📝 Screen Context:\n{context_text[:200]}...\n\n")
            self.text_area.insert(tk.END, f"🗣️ Suggested Answer:\n{answer}\n")
            self.text_area.insert(tk.END, "-"*40 + "\n")
            self.text_area.see(tk.END)
        self.root.after(0, _update)

    def clear_text_area(self):
        """Thread-safe clear of the text area."""
        def _update():
            self.text_area.delete(1.0, tk.END)
        self.root.after(0, _update)

    def run(self):
        self.root.mainloop()