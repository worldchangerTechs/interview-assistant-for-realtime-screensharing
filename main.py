import numpy as np
import sounddevice as sd
import faster_whisper
import time
import threading
from queue import Queue
import mss
from PIL import Image, ImageTk
import pytesseract
import openai
import os
import tkinter as tk
import keyboard
import subprocess
import sys
import ctypes
import base64
import shutil
from io import BytesIO
from dotenv import load_dotenv
from ghost_mode import GhostMode

# ==============================================================================
# LOAD ENVIRONMENT VARIABLES
# ==============================================================================
load_dotenv()

# Fallbacks if .env is missing
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "sk-placeholder")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o")
WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "large-v3")

# ==============================================================================
# CONFIGURATION
# ==============================================================================
class Config:
    # --- API ---
    OPENAI_API_KEY = OPENAI_API_KEY
    LLM_MODEL = LLM_MODEL
    
    # --- Audio ---
    SAMPLE_RATE = 16000
    CHANNELS = 1
    
    # --- Whisper ---
    WHISPER_MODEL = WHISPER_MODEL_SIZE
    WHISPER_DEVICE = "auto"    # 'cuda', 'cpu', 'auto'
    
    # --- UI ---
    UI_WIDTH = 800
    UI_HEIGHT = 600
    UI_POSITION = (50, 50)
    UI_ALPHA = 0.9
    UI_TOPMOST = True
    
    # --- Hotkeys ---
    HOTKEY_PEEK = "f8"
    HOTKEY_TOGGLE = "f9"
    HOTKEY_SNIP = "f10"
    HOTKEY_CLEAR = "f11"
    HOTKEY_EXIT = "f12"

# ==============================================================================
# ENGINES
# ==============================================================================
class AudioEngine:
    def __init__(self):
        self.queue = Queue()
        self.is_listening = False
        self.stream = None
        self._lock = threading.Lock()

    def _callback(self, indata, frames, time_info, status):
        if status:
            print(f"Audio Status: {status}")
        self.queue.put(indata.copy())

    def start(self):
        if self.is_listening: return
        with self._lock:
            try:
                self.stream = sd.InputStream(
                    samplerate=Config.SAMPLE_RATE,
                    channels=Config.CHANNELS,
                    callback=self._callback,
                    dtype='float32'
                )
                self.stream.start()
                self.is_listening = True
                print("[Audio] Started.")
            except Exception as e:
                print(f"[Audio] Error starting stream: {e}")

    def stop(self):
        if not self.is_listening: return
        with self._lock:
            if self.stream is not None:
                self.stream.stop()
                self.stream.close()
                self.stream = None
            self.is_listening = False
            print("[Audio] Stopped.")

    def get_chunk(self, timeout=0.1):
        try:
            return self.queue.get(timeout=timeout)
        except:
            return None

class TranscriptionEngine:
    def __init__(self):
        print(f"[Whisper] Loading model: {Config.WHISPER_MODEL}...")
        self.model = faster_whisper.WhisperModel(
            Config.WHISPER_MODEL,
            device=Config.WHISPER_DEVICE,
            compute_type="auto"
        )
        print("[Whisper] Ready.")

    def transcribe(self, audio_data):
        if audio_data is None or len(audio_data) == 0:
            return ""
        audio_float32 = np.asarray(audio_data, dtype=np.float32).reshape(-1)
        try:
            segments, _ = self.model.transcribe(
                audio_float32,
                beam_size=5,
                language="en",
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500)
            )
            return " ".join([s.text.strip() for s in segments]).strip()
        except Exception as e:
            print(f"[Whisper] Error: {e}")
            return ""

class ScreenEngine:
    def __init__(self):
        self.sct = mss.mss()
        self.selected_region = None
        self._tesseract_available = self._configure_tesseract()

    def _configure_tesseract(self):
        if shutil.which("tesseract"):
            return True
        for candidate in (
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        ):
            if os.path.isfile(candidate):
                pytesseract.pytesseract.tesseract_cmd = candidate
                return True
        return False

    def capture_virtual_desktop(self):
        """Captures the full virtual desktop (all monitors) and returns (PIL.Image, monitor_dict)."""
        with mss.mss() as sct:
            monitor = dict(sct.monitors[0])
            raw = sct.grab(monitor)
            pil_img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            return pil_img, monitor

    def capture_image(self, region=None):
        """Captures the selected region, explicit region, or primary monitor."""
        with mss.mss() as sct:
            target = region or self.selected_region or sct.monitors[1]
            raw = sct.grab(target)
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    def encode_image_base64(self, pil_img, max_width=1600):
        if pil_img is None:
            return None
        img = pil_img.copy()
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, max(1, int(img.height * ratio))), Image.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def get_screen_text(self, pil_img=None):
        if not self._tesseract_available:
            return ""
        try:
            img = pil_img.copy() if pil_img is not None else self.capture_image()
            img = img.convert('L')
            if img.size[0] > 1920:
                img = img.resize((1920, int(img.size[1] * 1920 / img.size[0])))
            return pytesseract.image_to_string(img).strip()
        except Exception as e:
            print(f"[Screen] OCR Error: {e}")
            return ""

    def trigger_native_snip(self):
        try:
            subprocess.Popen('snippingtool')
        except Exception as e:
            print(f"[Screen] Failed to trigger snipping tool: {e}")


class LLMEngine:
    def __init__(self):
        self.client = openai.OpenAI(api_key=Config.OPENAI_API_KEY)

    def _build_messages(self, question, context_text="", conversation_history=None, image_b64=None):
        system_prompt = """
You are a Senior Software Engineer and Interview Coach.
Your task is to help a candidate answer interview questions in real-time or via chat.

Guidelines:
1. Be concise, clear, and professional.
2. Provide technical depth but keep it easy to scan or read aloud.
3. If the question is behavioral, use the STAR method (Situation, Task, Action, Result).
4. If the question is technical, explain the concept clearly and mention best practices.
5. Keep spoken interview answers concise unless a detailed explanation or code is requested.
"""
        messages = [{"role": "system", "content": system_prompt.strip()}]

        if isinstance(conversation_history, list):
            messages.extend(conversation_history)
            history_block = ""
        elif conversation_history:
            history_block = f"Conversation Context:\n{conversation_history}\n\n"
        else:
            history_block = ""

        screen_block = f"Screen Context (Code/Notes visible to me):\n{context_text}\n\n" if context_text else ""
        user_prompt = f"{history_block}{screen_block}Question:\n{question}"

        if image_b64:
            content = [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}", "detail": "high"}},
            ]
        else:
            content = user_prompt

        messages.append({"role": "user", "content": content})
        return messages

    def generate_answer(self, question, context_text="", conversation_history=None, image_b64=None):
        messages = self._build_messages(question, context_text, conversation_history, image_b64=image_b64)
        try:
            response = self.client.chat.completions.create(
                model=Config.LLM_MODEL,
                messages=messages,
                temperature=0.7,
                max_tokens=700,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"Error generating answer: {str(e)}"

    def stream_answer(self, question, context_text="", conversation_history=None, image_b64=None):
        messages = self._build_messages(question, context_text, conversation_history, image_b64=image_b64)
        try:
            stream = self.client.chat.completions.create(
                model=Config.LLM_MODEL,
                messages=messages,
                temperature=0.7,
                max_tokens=700,
                stream=True,
            )
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            yield f"Error generating answer: {str(e)}"

class RegionSelector:
    """Fullscreen interactive overlay to select and adjust a screenshot region."""

    HANDLE_SIZE = 8
    HANDLE_CURSORS = {
        "nw": "size_nw_se",
        "se": "size_nw_se",
        "ne": "size_ne_sw",
        "sw": "size_ne_sw",
        "n": "size_ns",
        "s": "size_ns",
        "e": "size_we",
        "w": "size_we",
        "move": "fleur",
    }

    def __init__(self, parent_root, desktop_img, monitor, initial_region=None, on_complete=None):
        self.parent = parent_root
        self.desktop_img = desktop_img
        self.monitor = monitor
        self.on_complete = on_complete
        self.width = monitor["width"]
        self.height = monitor["height"]
        self.offset_x = monitor["left"]
        self.offset_y = monitor["top"]

        self.win = tk.Toplevel(parent_root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.width}x{self.height}+{self.offset_x}+{self.offset_y}")
        self.win.configure(bg="black")

        self.canvas = tk.Canvas(
            self.win,
            width=self.width,
            height=self.height,
            highlightthickness=0,
            cursor="crosshair",
        )
        self.canvas.pack(fill="both", expand=True)

        self._photo = ImageTk.PhotoImage(desktop_img)
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

        # Selection rectangle in canvas coordinates [x1, y1, x2, y2]
        if initial_region:
            x1 = max(0, initial_region["left"] - self.offset_x)
            y1 = max(0, initial_region["top"] - self.offset_y)
            x2 = min(self.width, x1 + initial_region["width"])
            y2 = min(self.height, y1 + initial_region["height"])
            self.box = [x1, y1, x2, y2] if (x2 - x1 >= 10 and y2 - y1 >= 10) else None
        else:
            self.box = None

        self._mode = None
        self._drag_start = (0, 0)
        self._orig_box = None

        # Top hint banner
        self.banner = tk.Frame(self.win, bg="#171717", highlightbackground="#3d3d3d", highlightthickness=1)
        self.banner.place(relx=0.5, y=14, anchor="n")
        tk.Label(
            self.banner,
            text="Drag to select  •  Drag box or handles to adjust  •  Enter = Capture  •  Esc = Cancel",
            font=("Segoe UI", 10),
            bg="#171717",
            fg="#ececec",
            padx=12,
            pady=5,
        ).pack()

        # Floating action bar
        self.toolbar = tk.Frame(self.win, bg="#171717", highlightbackground="#10a37f", highlightthickness=1)
        tk.Button(
            self.toolbar,
            text="✓ Capture",
            command=self._confirm,
            font=("Segoe UI", 9, "bold"),
            bg="#10a37f",
            fg="white",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(6, 4), pady=5)

        tk.Button(
            self.toolbar,
            text="🖥️ Full Screen",
            command=self._capture_full_screen,
            font=("Segoe UI", 9),
            bg="#2f2f2f",
            fg="#ececec",
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=4, pady=5)

        tk.Button(
            self.toolbar,
            text="✕ Cancel",
            command=self._cancel,
            font=("Segoe UI", 9),
            bg="#2f2f2f",
            fg="#ececec",
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(4, 6), pady=5)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Double-Button-1>", lambda e: self._confirm())
        self.canvas.bind("<Button-3>", lambda e: self._cancel())

        self.win.bind("<Return>", lambda e: self._confirm())
        self.win.bind("<space>", lambda e: self._confirm())
        self.win.bind("<Escape>", lambda e: self._cancel())
        self.win.protocol("WM_DELETE_WINDOW", self._cancel)

        self._draw()
        self.win.focus_force()

    def _get_handles(self, box):
        x1, y1, x2, y2 = box
        mx, my = (x1 + x2) // 2, (y1 + y2) // 2
        return {
            "nw": (x1, y1),
            "n": (mx, y1),
            "ne": (x2, y1),
            "e": (x2, my),
            "se": (x2, y2),
            "s": (mx, y2),
            "sw": (x1, y2),
            "w": (x1, my),
        }

    def _hit_test(self, x, y):
        if not self.box:
            return None
        pad = self.HANDLE_SIZE + 4
        for name, (hx, hy) in self._get_handles(self.box).items():
            if abs(x - hx) <= pad and abs(y - hy) <= pad:
                return name
        x1, y1, x2, y2 = self.box
        if x1 <= x <= x2 and y1 <= y <= y2:
            return "move"
        return None

    def _on_hover(self, event):
        hit = self._hit_test(event.x, event.y)
        self.canvas.config(cursor=self.HANDLE_CURSORS.get(hit, "crosshair"))

    def _on_press(self, event):
        hit = self._hit_test(event.x, event.y)
        self._drag_start = (event.x, event.y)
        if hit:
            self._mode = hit
            self._orig_box = list(self.box)
        else:
            self._mode = "new"
            self.box = [event.x, event.y, event.x, event.y]
            self._orig_box = None
        self._draw()

    def _on_drag(self, event):
        ex = max(0, min(self.width, event.x))
        ey = max(0, min(self.height, event.y))
        sx, sy = self._drag_start

        if self._mode == "new":
            x1, x2 = sorted((max(0, sx), ex))
            y1, y2 = sorted((max(0, sy), ey))
            self.box = [x1, y1, x2, y2]
        elif self._mode == "move" and self._orig_box:
            ox1, oy1, ox2, oy2 = self._orig_box
            w, h = ox2 - ox1, oy2 - oy1
            dx, dy = ex - sx, ey - sy
            nx1 = max(0, min(self.width - w, ox1 + dx))
            ny1 = max(0, min(self.height - h, oy1 + dy))
            self.box = [nx1, ny1, nx1 + w, ny1 + h]
        elif self._orig_box:
            x1, y1, x2, y2 = self._orig_box
            if "w" in self._mode:
                x1 = min(ex, x2 - 10)
            if "e" in self._mode:
                x2 = max(ex, x1 + 10)
            if "n" in self._mode:
                y1 = min(ey, y2 - 10)
            if "s" in self._mode:
                y2 = max(ey, y1 + 10)
            self.box = [max(0, x1), max(0, y1), min(self.width, x2), min(self.height, y2)]

        self._draw()

    def _on_release(self, event):
        if self.box and (self.box[2] - self.box[0] < 10 or self.box[3] - self.box[1] < 10):
            self.box = None
        self._mode = None
        self._orig_box = None
        self._draw()

    def _draw(self):
        self.canvas.delete("overlay")
        if not self.box:
            self.canvas.create_rectangle(
                0, 0, self.width, self.height,
                fill="black", stipple="gray50", outline="", tags="overlay"
            )
            self.toolbar.place(relx=0.5, y=62, anchor="n")
            return

        x1, y1, x2, y2 = self.box
        # Dim outside selection
        for rx1, ry1, rx2, ry2 in (
            (0, 0, self.width, y1),
            (0, y2, self.width, self.height),
            (0, y1, x1, y2),
            (x2, y1, self.width, y2),
        ):
            if rx2 > rx1 and ry2 > ry1:
                self.canvas.create_rectangle(
                    rx1, ry1, rx2, ry2,
                    fill="black", stipple="gray50", outline="", tags="overlay"
                )

        # Crisp border
        self.canvas.create_rectangle(x1, y1, x2, y2, outline="#10a37f", width=2, tags="overlay")

        # Resize handles
        hs = self.HANDLE_SIZE // 2
        for hx, hy in self._get_handles(self.box).values():
            self.canvas.create_rectangle(
                hx - hs, hy - hs, hx + hs, hy + hs,
                fill="#10a37f", outline="white", width=1, tags="overlay"
            )

        # Dimensions pill
        w, h = x2 - x1, y2 - y1
        label_y = max(14, y1 - 16)
        self.canvas.create_text(
            x1 + 6, label_y,
            text=f"{w} × {h} px",
            anchor="w",
            fill="#10a37f",
            font=("Segoe UI", 10, "bold"),
            tags="overlay",
        )

        # Position floating toolbar near bottom of selection
        tb_x = max(160, min(self.width - 160, (x1 + x2) // 2))
        tb_y = y2 + 12 if y2 + 58 <= self.height else max(56, y1 - 48)
        self.toolbar.place(x=tb_x, y=tb_y, anchor="n")

    def _finish(self, region_dict):
        self.win.destroy()
        if self.on_complete:
            if region_dict:
                x1 = region_dict["left"] - self.offset_x
                y1 = region_dict["top"] - self.offset_y
                x2 = x1 + region_dict["width"]
                y2 = y1 + region_dict["height"]
                cropped = self.desktop_img.crop((x1, y1, x2, y2))
                self.on_complete(cropped, region_dict)
            else:
                self.on_complete(None, None)

    def _confirm(self):
        if not self.box:
            self._capture_full_screen()
            return
        x1, y1, x2, y2 = self.box
        region = {
            "left": self.offset_x + x1,
            "top": self.offset_y + y1,
            "width": x2 - x1,
            "height": y2 - y1,
        }
        self._finish(region)

    def _capture_full_screen(self):
        with mss.mss() as sct:
            primary = dict(sct.monitors[1])
        self._finish(primary)

    def _cancel(self):
        self._finish(None)


# ==============================================================================
# UI OVERLAY
# ==============================================================================
class InterviewUI:
    BG_MAIN = "#212121"
    BG_HEADER = "#171717"
    BG_COMPOSER = "#2f2f2f"
    BG_USER_BUBBLE = "#2f2f2f"
    BG_ASSISTANT_CARD = "#262626"
    BG_CHIP = "#2a2a2a"
    BORDER_SUBTLE = "#3d3d3d"
    ACCENT_GREEN = "#10a37f"
    ACCENT_BLUE = "#0078d7"
    ACCENT_RED = "#d93025"
    FG_TEXT = "#ececec"
    FG_MUTED = "#9b9b9b"
    PLACEHOLDER = "Message AI Interview Assistant... (Enter to send, Shift+Enter for new line)"

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("AI Interview Assistant")
        self.root.geometry(f"{Config.UI_WIDTH}x{Config.UI_HEIGHT}+{Config.UI_POSITION[0]}+{Config.UI_POSITION[1]}")
        self.root.configure(bg=self.BG_MAIN)
        self.root.minsize(460, 420)

        if Config.UI_TOPMOST:
            self.root.attributes('-topmost', True)
        self.root.attributes('-alpha', Config.UI_ALPHA)

        # Initialize Ghost Mode
        self.ghost = GhostMode(self.root)

        # --- Layout ---
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # --- Top ChatGPT-style Header Bar ---
        self.header_frame = tk.Frame(self.root, bg=self.BG_HEADER, height=44)
        self.header_frame.grid(row=0, column=0, sticky='ew')
        self.header_frame.columnconfigure(1, weight=1)

        title_wrap = tk.Frame(self.header_frame, bg=self.BG_HEADER)
        title_wrap.grid(row=0, column=0, sticky='w', padx=12, pady=8)

        tk.Label(
            title_wrap,
            text="ChatGPT",
            font=('Segoe UI', 12, 'bold'),
            bg=self.BG_HEADER,
            fg=self.FG_TEXT,
        ).pack(side='left')

        tk.Label(
            title_wrap,
            text=f" {Config.LLM_MODEL}",
            font=('Segoe UI', 10),
            bg=self.BG_HEADER,
            fg=self.FG_MUTED,
        ).pack(side='left', padx=(2, 8))

        self.screen_badge = tk.Label(
            title_wrap,
            text="",
            font=('Segoe UI', 9),
            bg=self.BG_HEADER,
            fg=self.ACCENT_GREEN,
        )
        self.screen_badge.pack(side='left')

        header_btns = tk.Frame(self.header_frame, bg=self.BG_HEADER)
        header_btns.grid(row=0, column=2, sticky='e', padx=8, pady=6)

        self.btn_listen = tk.Button(
            header_btns,
            text="🎙️ Listen (F9)",
            command=self._toggle_listening,
            font=('Segoe UI', 9, 'bold'),
            bg=self.ACCENT_BLUE,
            fg='white',
            relief='flat',
            padx=8,
            pady=3,
            cursor='hand2',
        )
        self.btn_listen.pack(side='left', padx=3)

        tk.Button(
            header_btns,
            text="📷 Screenshot (F10)",
            command=self._trigger_snip,
            font=('Segoe UI', 9),
            bg=self.BG_COMPOSER,
            fg=self.FG_TEXT,
            relief='flat',
            padx=8,
            pady=3,
            cursor='hand2',
        ).pack(side='left', padx=3)

        tk.Button(
            header_btns,
            text="👁️ Ghost (F8)",
            command=self._toggle_ghost,
            font=('Segoe UI', 9),
            bg=self.BG_COMPOSER,
            fg=self.FG_TEXT,
            relief='flat',
            padx=8,
            pady=3,
            cursor='hand2',
        ).pack(side='left', padx=3)

        tk.Button(
            header_btns,
            text="＋ New Chat (F11)",
            command=self._clear_context,
            font=('Segoe UI', 9),
            bg=self.BG_COMPOSER,
            fg=self.FG_TEXT,
            relief='flat',
            padx=8,
            pady=3,
            cursor='hand2',
        ).pack(side='left', padx=3)

        # --- Chat Area ---
        self.chat_frame = tk.Frame(self.root, bg=self.BG_MAIN)
        self.chat_frame.grid(row=1, column=0, sticky='nsew', padx=8, pady=(6, 4))

        self.chat_canvas = tk.Canvas(self.chat_frame, bg=self.BG_MAIN, highlightthickness=0)
        self.scrollbar = tk.Scrollbar(self.chat_frame, orient="vertical", command=self.chat_canvas.yview)
        self.chat_frame_inner = tk.Frame(self.chat_canvas, bg=self.BG_MAIN)

        self.chat_frame_inner.bind("<Configure>", self._on_inner_configure)
        self._canvas_window = self.chat_canvas.create_window((0, 0), window=self.chat_frame_inner, anchor='nw')
        self.chat_canvas.bind("<Configure>", self._on_canvas_configure)
        self.chat_canvas.configure(yscrollcommand=self.scrollbar.set)

        self.chat_canvas.pack(side='left', fill='both', expand=True)
        self.scrollbar.pack(side='right', fill='y')

        # Make canvas scroll with mouse wheel
        self.chat_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # --- ChatGPT-style Input Composer ---
        composer_outer = tk.Frame(self.root, bg=self.BG_MAIN)
        composer_outer.grid(row=2, column=0, sticky='ew', padx=14, pady=(4, 8))
        composer_outer.columnconfigure(0, weight=1)

        self.input_frame = tk.Frame(
            composer_outer,
            bg=self.BG_COMPOSER,
            highlightbackground=self.BORDER_SUBTLE,
            highlightthickness=1,
        )
        self.input_frame.grid(row=0, column=0, sticky='ew')
        self.input_frame.columnconfigure(0, weight=1)

        self.input_text = tk.Text(
            self.input_frame,
            height=2,
            wrap='word',
            font=('Segoe UI', 11),
            bg=self.BG_COMPOSER,
            fg=self.FG_MUTED,
            insertbackground='white',
            relief='flat',
            padx=10,
            pady=8,
        )
        self.input_text.grid(row=0, column=0, columnspan=2, sticky='ew')
        self._has_placeholder = True
        self.input_text.insert("1.0", self.PLACEHOLDER)

        self.input_text.bind("<Button-1>", self._on_input_click)
        self.input_text.bind("<FocusIn>", self._on_input_focus_in)
        self.input_text.bind("<FocusOut>", self._on_input_focus_out)
        self.input_text.bind("<Return>", self._on_enter_key)
        self.input_text.bind("<Shift-Return>", self._on_shift_enter)

        composer_actions = tk.Frame(self.input_frame, bg=self.BG_COMPOSER)
        composer_actions.grid(row=1, column=0, columnspan=2, sticky='ew', padx=8, pady=(0, 6))

        tk.Button(
            composer_actions,
            text="📎 Screen",
            command=self._attach_screen,
            font=('Segoe UI', 9),
            bg="#3a3a3a",
            fg=self.FG_TEXT,
            relief='flat',
            padx=8,
            pady=3,
            cursor='hand2',
        ).pack(side='left', padx=(0, 6))

        self.btn_mic_small = tk.Button(
            composer_actions,
            text="🎙️ Voice",
            command=self._toggle_listening,
            font=('Segoe UI', 9),
            bg="#3a3a3a",
            fg=self.FG_TEXT,
            relief='flat',
            padx=8,
            pady=3,
            cursor='hand2',
        )
        self.btn_mic_small.pack(side='left')

        self.btn_send = tk.Button(
            composer_actions,
            text="↑ Send",
            command=self._submit_question,
            font=('Segoe UI', 9, 'bold'),
            bg=self.FG_TEXT,
            fg="#111111",
            relief='flat',
            padx=12,
            pady=3,
            cursor='hand2',
        )
        self.btn_send.pack(side='right')

        # --- Status Bar ---
        self.status_bar = tk.Label(
            self.root,
            text="Status: Ready",
            anchor='w',
            font=('Segoe UI', 9),
            bg=self.BG_HEADER,
            fg=self.FG_MUTED,
            padx=10,
            pady=4,
        )
        self.status_bar.grid(row=3, column=0, sticky='ew')

        # Allow dragging window from header bar
        self._drag_offset = None
        self.header_frame.bind('<Button-1>', self._start_drag)
        self.header_frame.bind('<B1-Motion>', self._on_drag)

        # Callbacks (set by InterviewAssistant)
        self.on_toggle_listening = None
        self.on_trigger_snip = None
        self.on_attach_screen = None
        self.on_clear_context = None
        self.on_submit_question = None

        self._message_labels = []
        self._assistant_messages = {}
        self._msg_seq = 0
        self._welcome_frame = None

        self._show_welcome()

    def _enable_keyboard_focus(self):
        """Ensure Windows allows typing in the composer even when GhostMode sets WS_EX_NOACTIVATE."""
        try:
            hwnd = getattr(self.ghost, "hwnd", None)
            if hwnd:
                GWL_EXSTYLE = -20
                WS_EX_NOACTIVATE = 0x08000000
                ex_style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                if ex_style & WS_EX_NOACTIVATE:
                    ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style & ~WS_EX_NOACTIVATE)
            self.root.focus_force()
            self.input_text.focus_set()
        except Exception:
            self.input_text.focus_set()

    def _on_input_click(self, event=None):
        self._enable_keyboard_focus()

    def _on_input_focus_in(self, event=None):
        if self._has_placeholder:
            self.input_text.delete("1.0", tk.END)
            self.input_text.config(fg=self.FG_TEXT)
            self._has_placeholder = False

    def _on_input_focus_out(self, event=None):
        content = self.input_text.get("1.0", tk.END).strip()
        if not content:
            self.input_text.delete("1.0", tk.END)
            self.input_text.insert("1.0", self.PLACEHOLDER)
            self.input_text.config(fg=self.FG_MUTED)
            self._has_placeholder = True

    def _on_enter_key(self, event=None):
        self._submit_question()
        return "break"

    def _on_shift_enter(self, event=None):
        return None

    def _show_welcome(self):
        if self._welcome_frame and self._welcome_frame.winfo_exists():
            return
        self._welcome_frame = tk.Frame(self.chat_frame_inner, bg=self.BG_MAIN, pady=28)
        self._welcome_frame.pack(fill='both', expand=True, padx=20)

        tk.Label(
            self._welcome_frame,
            text="What can I help with?",
            font=('Segoe UI', 18, 'bold'),
            bg=self.BG_MAIN,
            fg=self.FG_TEXT,
        ).pack(pady=(8, 6))

        tk.Label(
            self._welcome_frame,
            text="Ask a question below, attach your screen, or press F9 for live audio coaching.",
            font=('Segoe UI', 10),
            bg=self.BG_MAIN,
            fg=self.FG_MUTED,
            wraplength=520,
        ).pack(pady=(0, 18))

        prompts = [
            "Explain the code or question currently on my screen",
            "Help me structure a behavioral answer using STAR",
            "Give me a concise technical explanation with trade-offs",
            "What follow-up questions should I ask the interviewer?",
        ]
        chips_frame = tk.Frame(self._welcome_frame, bg=self.BG_MAIN)
        chips_frame.pack(fill='x', padx=10)

        for prompt in prompts:
            btn = tk.Button(
                chips_frame,
                text=f"💬  {prompt}",
                command=lambda p=prompt: self._submit_text(p),
                font=('Segoe UI', 10),
                bg=self.BG_CHIP,
                fg=self.FG_TEXT,
                activebackground="#383838",
                activeforeground=self.FG_TEXT,
                relief='flat',
                anchor='w',
                padx=14,
                pady=8,
                cursor='hand2',
            )
            btn.pack(fill='x', pady=4)

    def _hide_welcome(self):
        if self._welcome_frame and self._welcome_frame.winfo_exists():
            self._welcome_frame.destroy()
        self._welcome_frame = None

    def _on_inner_configure(self, event=None):
        self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.chat_canvas.itemconfig(self._canvas_window, width=event.width)
        wrap = max(240, event.width - 110)
        for lbl in self._message_labels:
            if lbl.winfo_exists():
                lbl.configure(wraplength=wrap)

    def _on_mousewheel(self, event):
        if self.chat_frame_inner.winfo_reqheight() > self.chat_canvas.winfo_height():
            self.chat_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _start_drag(self, event):
        if isinstance(event.widget, (tk.Entry, tk.Text, tk.Button, tk.Scrollbar)):
            self._drag_offset = None
            return
        self._drag_offset = (event.x, event.y)

    def _on_drag(self, event):
        if self._drag_offset:
            x = self.root.winfo_x() + event.x - self._drag_offset[0]
            y = self.root.winfo_y() + event.y - self._drag_offset[1]
            self.root.geometry(f"+{x}+{y}")

    def _toggle_ghost(self):
        self.ghost.toggle_visibility()

    def _toggle_listening(self):
        if self.on_toggle_listening:
            self.on_toggle_listening()

    def _trigger_snip(self):
        if self.on_trigger_snip:
            self.on_trigger_snip()

    def _attach_screen(self):
        if self.on_attach_screen:
            self.on_attach_screen()
        elif self.on_trigger_snip:
            self.on_trigger_snip()

    def _clear_context(self):
        if self.on_clear_context:
            self.on_clear_context()

    def _submit_question(self):
        if self._has_placeholder:
            return
        question = self.input_text.get("1.0", tk.END).strip()
        if not question:
            return
        self.input_text.delete("1.0", tk.END)
        self._submit_text(question)

    def _submit_text(self, question):
        if self.on_submit_question:
            self.on_submit_question(question)

    def _copy_to_clipboard(self, text):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.update_status("Copied response to clipboard")
        except Exception:
            pass

    def _scroll_to_bottom(self):
        self.chat_frame_inner.update_idletasks()
        self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all"))
        self.chat_canvas.yview_moveto(1.0)

    def set_listening_state(self, is_listening):
        def _update():
            if is_listening:
                self.btn_listen.config(text="🔴 Listening (F9)", bg=self.ACCENT_RED)
                self.btn_mic_small.config(text="🔴 Stop Mic", bg=self.ACCENT_RED)
            else:
                self.btn_listen.config(text="🎙️ Listen (F9)", bg=self.ACCENT_BLUE)
                self.btn_mic_small.config(text="🎙️ Voice", bg="#3a3a3a")
        self.root.after(0, _update)

    def set_screen_badge(self, has_context, label_text=None):
        def _update():
            if has_context:
                text = label_text or "● Screen Attached"
            else:
                text = ""
            self.screen_badge.config(text=text)
        self.root.after(0, _update)

    def open_region_selector(self, screen_engine, callback):
        """Hides the overlay briefly, captures the desktop, and lets the user adjust a screenshot region."""
        def _launch():
            was_hidden = getattr(self.ghost, "is_hidden", False)
            self.root.withdraw()
            self.root.update_idletasks()

            def _open_after_hide():
                try:
                    desktop_img, monitor = screen_engine.capture_virtual_desktop()
                except Exception as e:
                    print(f"[Screen] Capture Error: {e}")
                    if not was_hidden:
                        self.root.deiconify()
                    callback(None, None)
                    return

                def _done(cropped, region):
                    if not was_hidden:
                        self.root.deiconify()
                        self.root.lift()
                    callback(cropped, region)

                RegionSelector(
                    self.root,
                    desktop_img,
                    monitor,
                    initial_region=screen_engine.selected_region,
                    on_complete=_done,
                )

            self.root.after(140, _open_after_hide)

        self.root.after(0, _launch)

    def update_status(self, status_text):
        def _update():
            self.status_bar.config(text=f"Status: {status_text}")
        self.root.after(0, _update)

    def add_user_message(self, question, source="You", context_text=""):
        def _update():
            self._hide_welcome()
            wrap = max(240, self.chat_canvas.winfo_width() - 120)

            row = tk.Frame(self.chat_frame_inner, bg=self.BG_MAIN)
            row.pack(fill='x', padx=10, pady=(10, 4))

            bubble = tk.Frame(row, bg=self.BG_USER_BUBBLE, padx=14, pady=10)
            bubble.pack(side='right', anchor='e')

            tk.Label(
                bubble,
                text=source,
                font=('Segoe UI', 9, 'bold'),
                bg=self.BG_USER_BUBBLE,
                fg="#9cdcfe",
                anchor='e',
            ).pack(fill='x', pady=(0, 2))

            q_lbl = tk.Label(
                bubble,
                text=question,
                font=('Segoe UI', 11),
                bg=self.BG_USER_BUBBLE,
                fg=self.FG_TEXT,
                justify='left',
                anchor='w',
                wraplength=wrap,
            )
            q_lbl.pack(fill='x')
            self._message_labels.append(q_lbl)

            if context_text:
                ctx_lbl = tk.Label(
                    bubble,
                    text="📝 Screen context attached",
                    font=('Segoe UI', 8),
                    bg=self.BG_USER_BUBBLE,
                    fg=self.ACCENT_GREEN,
                    anchor='e',
                )
                ctx_lbl.pack(fill='x', pady=(4, 0))

            self._scroll_to_bottom()
        self.root.after(0, _update)

    def begin_assistant_message(self):
        self._msg_seq += 1
        msg_id = self._msg_seq

        def _create():
            self._hide_welcome()
            wrap = max(240, self.chat_canvas.winfo_width() - 110)

            row = tk.Frame(self.chat_frame_inner, bg=self.BG_MAIN)
            row.pack(fill='x', padx=10, pady=(4, 12))

            avatar = tk.Label(
                row,
                text="AI",
                font=('Segoe UI', 9, 'bold'),
                bg=self.ACCENT_GREEN,
                fg='white',
                width=3,
                pady=4,
            )
            avatar.pack(side='left', anchor='n', padx=(0, 10), pady=2)

            body = tk.Frame(row, bg=self.BG_ASSISTANT_CARD, padx=12, pady=10)
            body.pack(side='left', fill='x', expand=True)

            top_bar = tk.Frame(body, bg=self.BG_ASSISTANT_CARD)
            top_bar.pack(fill='x', pady=(0, 4))

            tk.Label(
                top_bar,
                text="Assistant",
                font=('Segoe UI', 9, 'bold'),
                bg=self.BG_ASSISTANT_CARD,
                fg=self.FG_MUTED,
            ).pack(side='left')

            copy_btn = tk.Button(
                top_bar,
                text="Copy",
                font=('Segoe UI', 8),
                bg="#353535",
                fg=self.FG_MUTED,
                relief='flat',
                padx=6,
                pady=1,
                state='disabled',
                cursor='hand2',
            )
            copy_btn.pack(side='right')

            msg_lbl = tk.Label(
                body,
                text="Thinking...",
                font=('Segoe UI', 11),
                bg=self.BG_ASSISTANT_CARD,
                fg=self.FG_MUTED,
                justify='left',
                anchor='w',
                wraplength=wrap,
            )
            msg_lbl.pack(fill='x')
            self._message_labels.append(msg_lbl)
            self._assistant_messages[msg_id] = (msg_lbl, copy_btn)
            self._scroll_to_bottom()

        self.root.after(0, _create)
        return msg_id

    def update_assistant_message(self, msg_id, text):
        def _update():
            entry = self._assistant_messages.get(msg_id)
            if not entry:
                return
            msg_lbl, _ = entry
            if msg_lbl.winfo_exists():
                msg_lbl.config(text=text, fg=self.FG_TEXT)
                self._scroll_to_bottom()
        self.root.after(0, _update)

    def finish_assistant_message(self, msg_id, final_text):
        def _update():
            entry = self._assistant_messages.get(msg_id)
            if not entry:
                return
            msg_lbl, copy_btn = entry
            if msg_lbl.winfo_exists():
                msg_lbl.config(text=final_text, fg=self.FG_TEXT)
            if copy_btn.winfo_exists():
                copy_btn.config(
                    state='normal',
                    fg=self.FG_TEXT,
                    command=lambda t=final_text: self._copy_to_clipboard(t),
                )
            self._scroll_to_bottom()
            self.ghost.pulse()
        self.root.after(0, _update)

    def append_answer(self, question, answer, context_text=""):
        self.add_user_message(question, source="🎤 Interviewer", context_text=context_text)
        msg_id = self.begin_assistant_message()
        self.finish_assistant_message(msg_id, answer)

    def clear_text_area(self):
        def _update():
            for child in self.chat_frame_inner.winfo_children():
                child.destroy()
            self._message_labels.clear()
            self._assistant_messages.clear()
            self._welcome_frame = None
            self.chat_canvas.configure(scrollregion=(0, 0, 0, 0))
            self._show_welcome()
        self.root.after(0, _update)

    def run(self):
        self.root.mainloop()


class HotkeyManager:
    def __init__(self):
        self._callbacks = {}
        self._running = True

    def register(self, hotkey, callback):
        self._callbacks[hotkey] = callback

    def start(self):
        def _listen():
            while self._running:
                for hotkey, callback in list(self._callbacks.items()):
                    try:
                        if keyboard.is_pressed(hotkey):
                            callback()
                            while self._running and keyboard.is_pressed(hotkey):
                                time.sleep(0.02)
                    except Exception as e:
                        print(f"[Hotkey] Error checking '{hotkey}': {e}")
                time.sleep(0.05)

        threading.Thread(target=_listen, daemon=True).start()

    def stop(self):
        self._running = False


# ==============================================================================
# APPLICATION ORCHESTRATOR
# ==============================================================================
class InterviewAssistant:
    def __init__(self):
        self.ui = InterviewUI()
        self.audio = AudioEngine()
        self.screen = ScreenEngine()
        self.llm = LLMEngine()
        self.hotkeys = HotkeyManager()
        self.transcriber = None

        self._running = True
        self._transcriber_ready = threading.Event()
        self._history = []
        self._screen_context = ""
        self._screen_image_b64 = None
        self._selecting_region = False
        self._state_lock = threading.Lock()

        # Bind UI buttons & close handler
        self.ui.on_toggle_listening = self.toggle_listening
        self.ui.on_trigger_snip = self.trigger_snip
        self.ui.on_attach_screen = self.attach_screen_context
        self.ui.on_clear_context = self.clear_context
        self.ui.on_submit_question = self.submit_manual_question
        self.ui.root.protocol("WM_DELETE_WINDOW", self.stop)

        # Register global hotkeys
        self.hotkeys.register(Config.HOTKEY_PEEK, self.toggle_ghost)
        self.hotkeys.register(Config.HOTKEY_TOGGLE, self.toggle_listening)
        self.hotkeys.register(Config.HOTKEY_SNIP, self.trigger_snip)
        self.hotkeys.register(Config.HOTKEY_CLEAR, self.clear_context)
        self.hotkeys.register(Config.HOTKEY_EXIT, self.stop)

    def toggle_ghost(self):
        self.ui.root.after(0, self.ui.ghost.toggle_visibility)

    def _answer_question(self, question, source="🎤 Interviewer"):
        self.ui.update_status("Generating answer...")
        with self._state_lock:
            context = self._screen_context
            image_b64 = self._screen_image_b64
            history_msgs = list(self._history[-10:])

        if not context and not image_b64:
            img = self.screen.capture_image()
            image_b64 = self.screen.encode_image_base64(img)
            context = self.screen.get_screen_text(img)

        badge_context = context or ("Screenshot" if image_b64 else "")
        self.ui.add_user_message(question, source=source, context_text=badge_context)
        msg_id = self.ui.begin_assistant_message()

        chunks = []
        last_flush = time.time()
        for delta in self.llm.stream_answer(
            question=question,
            context_text=context,
            conversation_history=history_msgs,
            image_b64=image_b64,
        ):
            chunks.append(delta)
            now = time.time()
            if now - last_flush >= 0.05:
                self.ui.update_assistant_message(msg_id, "".join(chunks))
                last_flush = now

        full_answer = "".join(chunks).strip() or "No response received."
        self.ui.finish_assistant_message(msg_id, full_answer)

        with self._state_lock:
            self._history.append({"role": "user", "content": question})
            self._history.append({"role": "assistant", "content": full_answer})

        self.ui.update_status("Listening..." if self.audio.is_listening else "Ready")

    def submit_manual_question(self, question):
        threading.Thread(target=self._answer_question, args=(question, "You"), daemon=True).start()

    def _load_transcriber(self):
        self.ui.update_status(f"Loading Whisper ({Config.WHISPER_MODEL})...")
        try:
            self.transcriber = TranscriptionEngine()
            self._transcriber_ready.set()
            self.ui.update_status("Ready (Press F9 to Listen or type below)")
        except Exception as e:
            print(f"[Whisper] Failed to load model: {e}")
            self.ui.update_status(f"Whisper error: {e}")

    def toggle_listening(self):
        if self.audio.is_listening:
            self.audio.stop()
            self.ui.set_listening_state(False)
            self.ui.update_status("Idle (Press F9 to Listen)")
        else:
            if not self._transcriber_ready.is_set():
                self.ui.update_status("Still loading Whisper model...")
                return
            self.audio.start()
            if self.audio.is_listening:
                self.ui.set_listening_state(True)
                self.ui.update_status("Listening...")
            else:
                self.ui.set_listening_state(False)
                self.ui.update_status("Audio error (check microphone/loopback)")

    def _store_captured_screenshot(self, cropped_img, region):
        image_b64 = self.screen.encode_image_base64(cropped_img)
        text = self.screen.get_screen_text(cropped_img)
        with self._state_lock:
            if region:
                self.screen.selected_region = region
            self._screen_image_b64 = image_b64
            self._screen_context = text
        dims = f"{region['width']}×{region['height']}" if region else f"{cropped_img.width}×{cropped_img.height}"
        self.ui.set_screen_badge(True, f"● Region {dims}")
        status = f"Screenshot captured ({dims})"
        if self.audio.is_listening:
            status = f"Listening... ({dims} captured)"
        self.ui.update_status(status)

    def attach_screen_context(self):
        def _capture():
            self.ui.update_status("Capturing screen...")
            img = self.screen.capture_image()
            self._store_captured_screenshot(img, self.screen.selected_region)

        threading.Thread(target=_capture, daemon=True).start()

    def trigger_snip(self):
        with self._state_lock:
            if self._selecting_region:
                return
            self._selecting_region = True

        self.ui.update_status("Select & adjust screenshot area (Esc to cancel)...")

        def _on_selected(cropped_img, region):
            with self._state_lock:
                self._selecting_region = False
            if cropped_img is None or region is None:
                self.ui.update_status("Listening..." if self.audio.is_listening else "Screenshot cancelled")
                return
            threading.Thread(
                target=self._store_captured_screenshot,
                args=(cropped_img, region),
                daemon=True,
            ).start()

        self.ui.open_region_selector(self.screen, _on_selected)

    def clear_context(self):
        with self._state_lock:
            self._history.clear()
            self._screen_context = ""
            self._screen_image_b64 = None
        self.ui.set_screen_badge(False)
        self.ui.clear_text_area()
        self.ui.update_status("Listening..." if self.audio.is_listening else "New chat started")

    def _processing_loop(self):
        buffer = []
        buffered_samples = 0
        silence_chunks = 0
        speech_detected = False

        sample_rate = Config.SAMPLE_RATE
        min_samples = int(sample_rate * 1.0)
        max_samples = int(sample_rate * 10.0)
        silence_threshold = 0.01
        silence_chunks_limit = 8  # ~0.8s of silence at 0.1s chunk timeout

        while self._running:
            if not self.audio.is_listening or not self._transcriber_ready.is_set():
                buffer.clear()
                buffered_samples = 0
                silence_chunks = 0
                speech_detected = False
                time.sleep(0.1)
                continue

            chunk = self.audio.get_chunk(timeout=0.1)
            if chunk is None:
                if speech_detected and buffered_samples >= min_samples:
                    silence_chunks += 1
                else:
                    continue
            else:
                buffer.append(chunk)
                buffered_samples += len(chunk)
                rms = float(np.sqrt(np.mean(np.square(chunk))))
                if rms >= silence_threshold:
                    speech_detected = True
                    silence_chunks = 0
                elif speech_detected:
                    silence_chunks += 1

            should_flush = (
                (speech_detected and silence_chunks >= silence_chunks_limit and buffered_samples >= min_samples)
                or buffered_samples >= max_samples
            )
            if not should_flush:
                continue

            audio_segment = np.concatenate(buffer, axis=0)
            buffer.clear()
            buffered_samples = 0
            silence_chunks = 0
            speech_detected = False

            self.ui.update_status("Transcribing...")
            transcript = self.transcriber.transcribe(audio_segment)
            if transcript and len(transcript) > 3:
                self._answer_question(transcript)
            elif self.audio.is_listening:
                self.ui.update_status("Listening...")

    def start(self):
        threading.Thread(target=self._load_transcriber, daemon=True).start()
        threading.Thread(target=self._processing_loop, daemon=True).start()
        self.hotkeys.start()
        self.ui.run()

    def stop(self):
        self._running = False
        self.audio.stop()
        self.hotkeys.stop()
        try:
            self.ui.ghost.destroy()
            self.ui.root.after(0, self.ui.root.quit)
        except Exception:
            pass


def main():
    app = InterviewAssistant()
    app.start()


if __name__ == "__main__":
    main()