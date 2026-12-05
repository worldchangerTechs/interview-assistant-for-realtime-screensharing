import json
import os
import threading
import time
from queue import Queue

import numpy as np

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o")
WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "large-v3")

# Fallback order (Groq -> Mistral -> OpenAI -> Gemini -> the rest)
LLM_ORDER = [p.strip().lower() for p in os.getenv("LLM_ORDER", "groq,mistral,openai,gemini").split(",") if p.strip()]

# Provider table: name -> (base_url, api_key_env, default_model)
PROVIDERS = {
    "groq":      ("https://api.groq.com/openai/v1",          "GROQ_API_KEY",      "llama-3.3-70b-versatile"),
    "mistral":   ("https://api.mistral.ai/v1",               "MISTRAL_API_KEY",   "mistral-large-latest"),
    "openai":    ("https://api.openai.com/v1",               "OPENAI_API_KEY",    LLM_MODEL or "gpt-4o"),
    "gemini":    ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "gemini-2.0-flash"),
    "nvidia":    ("https://integrate.api.nvidia.com/v1",     "NVIDIA_API_KEY",    "meta/llama-3.3-70b-instruct"),
    "deepseek":  ("https://api.deepseek.com/v1",             "DEEPSEEK_API_KEY",  "deepseek-chat"),
    "cerebras":  ("https://api.cerebras.ai/v1",              "CEREBRAS_API_KEY",  "llama-3.3-70b"),
    "sambanova": ("https://api.sambanova.ai/v1",             "SAMBANOVA_API_KEY", "Meta-Llama-3.3-70B-Instruct"),
    "anthropic": ("https://api.anthropic.com/v1",            "ANTHROPIC_API_KEY", "claude-3-5-sonnet-latest"),
    "local":     (os.getenv("LOCAL_BASE_URL", "http://localhost:1234/v1"), "LOCAL_API_KEY", os.getenv("LOCAL_MODEL", "qwen2.5-7b-instruct")),
}

SAMPLE_RATE = 16000
CHANNELS = 1

HISTORY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ghost_history.json")


def _push_js(js_code):
    try:
        import webview
        if webview.windows:
            webview.windows[0].evaluate_js(js_code)
    except Exception as e:
        print(f"[GhostAPI] push_js failed: {e}", flush=True)


def _load_history():
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save_history(items):
    try:
        with open(HISTORY_PATH, "w", encoding="utf-8") as f:
            json.dump(items[-200:], f, ensure_ascii=False)
    except Exception as e:
        print(f"[GhostAPI] save_history failed: {e}", flush=True)


class GhostApi:
    """Backend bridge exposed to ghost_ui.html via pywebview js_api."""

    def __init__(self):
        self._clients = {}
        self._whisper = None
        self._whisper_lock = threading.Lock()
        self._mic_stream = None
        self._mic_queue = Queue()
        self._mic_running = False
        self._mic_thread = None
        self._mic_buffer = []
        self._transcribing = False

    # ------------------------------------------------------------------ LLM
    def _client_for(self, name):
        if name in self._clients:
            return self._clients[name]
        base_url, key_env, default_model = PROVIDERS[name]
        api_key = os.getenv(key_env, "")
        if not api_key and name not in ("local",):
            return None
        from openai import OpenAI
        # Groq keeps its original (cold-start tolerant) behavior; every other
        # provider fails fast so a dead/unfunded key never stalls the fallback.
        if name == "groq":
            client = OpenAI(api_key=api_key or "not-needed", base_url=base_url)
        else:
            client = OpenAI(
                api_key=api_key or "not-needed",
                base_url=base_url,
                timeout=6.0,
                max_retries=0,
            )
        self._clients[name] = (client, os.getenv(f"{name.upper()}_MODEL", default_model))
        return self._clients[name]

    def _ordered_providers(self):
        seen = []
        for name in LLM_ORDER:
            if name in PROVIDERS and name not in seen:
                seen.append(name)
        for name in PROVIDERS:
            if name not in seen:
                seen.append(name)
        return seen

    def _retrieve_context(self, question):
        """Best-effort web RAG (DuckDuckGo HTML). Never fatal."""
        try:
            import urllib.parse
            import urllib.request
            import re
            q = urllib.parse.quote(question)
            url = f"https://html.duckduckgo.com/html/?q={q}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                html = resp.read().decode("utf-8", "ignore")
            snippets = re.findall(r"result__snippet[^>]*>(.*?)</a>", html, re.S)
            cleaned = []
            for s in snippets[:4]:
                s = re.sub(r"<[^>]+>", "", s)
                s = re.sub(r"\s+", " ", s).strip()
                if s:
                    cleaned.append(s)
            if cleaned:
                return "Recent web context (use if relevant):\n- " + "\n- ".join(cleaned)
        except Exception as e:
            print(f"[GhostAPI] RAG lookup skipped: {e}", flush=True)
        return ""

    def ask(self, qid, question, history_json=""):
        def _worker():
            try:
                try:
                    history = json.loads(history_json) if history_json else []
                except Exception:
                    history = []
                context = self._retrieve_context(question) if os.getenv("RAG_ENABLED", "0") == "1" else ""
                system = (
                    "You are intASS, a concise real-time interview assistant. "
                    "Answer clearly and briefly. When recent web context is provided, "
                    "use it and note that it is up-to-date."
                )
                messages = [{"role": "system", "content": system}]
                if context:
                    messages.append({"role": "system", "content": context})
                messages.extend(history[-10:])
                messages.append({"role": "user", "content": question})

                answer = None
                used = None
                errors = []
                for name in self._ordered_providers():
                    entry = self._client_for(name)
                    if not entry:
                        continue
                    client, model = entry
                    chunks = []
                    try:
                        stream = client.chat.completions.create(
                            model=model,
                            messages=messages,
                            temperature=0.7,
                            max_tokens=400,
                            stream=True,
                        )
                        for chunk in stream:
                            if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                                piece = chunk.choices[0].delta.content
                                chunks.append(piece)
                                _push_js(
                                    f"window.receiveAnswerPartial && window.receiveAnswerPartial({json.dumps(qid)}, {json.dumps(piece)})"
                                )
                        answer = "".join(chunks).strip()
                        used = name
                        break
                    except Exception as e:
                        errors.append(f"{name}: {e}")
                        print(f"[GhostAPI] provider {name} failed: {e}", flush=True)
                        if chunks:
                            # partial already streamed; stop trying others
                            answer = "".join(chunks).strip()
                            used = name
                            break
                if answer is None:
                    answer = "All providers failed. " + " | ".join(errors[:3])
                else:
                    print(f"[GhostAPI] answered via {used}", flush=True)
            except Exception as e:
                answer = f"Error: {e}"
            _push_js(
                f"window.receiveAnswer && window.receiveAnswer({json.dumps(qid)}, {json.dumps(answer)})"
            )

        threading.Thread(target=_worker, daemon=True).start()
        return True

    # ------------------------------------------------------------------ Mic
    def _get_whisper(self):
        if self._whisper is None:
            with self._whisper_lock:
                if self._whisper is None:
                    from faster_whisper import WhisperModel
                    size = WHISPER_MODEL_SIZE
                    if size not in ("tiny", "base", "small", "medium"):
                        size = "base"
                    print(f"[GhostAPI] Loading Whisper {size} (int8)...", flush=True)
                    self._whisper = WhisperModel(size, device="cpu", compute_type="int8")
                    print("[GhostAPI] Whisper ready.", flush=True)
        return self._whisper

    def start_mic(self):
        if self._mic_running:
            return True
        import sounddevice as sd
        self._mic_queue = Queue()
        self._mic_buffer = []
        self._mic_running = True
        self._transcribing = False

        def _cb(indata, frames, time_info, status):
            if status:
                print(f"[GhostAPI] audio: {status}", flush=True)
            try:
                self._mic_queue.put_nowait(indata.copy())
            except Exception:
                pass

        try:
            self._mic_stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=CHANNELS, callback=_cb, dtype="float32"
            )
            self._mic_stream.start()
        except Exception as e:
            self._mic_running = False
            _push_js(f"window.receiveMicError && window.receiveMicError({json.dumps(str(e))})")
            return False

        threading.Thread(target=self._prefetch_whisper, daemon=True).start()
        self._mic_thread = threading.Thread(target=self._mic_loop, daemon=True)
        self._mic_thread.start()
        _push_js("window.receiveMicState && window.receiveMicState('listening')")
        return True

    def _prefetch_whisper(self):
        try:
            self._get_whisper()
            print("[GhostAPI] Whisper ready.", flush=True)
        except Exception as e:
            print(f"[GhostAPI] Whisper preload error: {e}", flush=True)

    def _drain_queue(self):
        chunks = []
        while True:
            try:
                chunks.append(self._mic_queue.get_nowait())
            except Exception:
                break
        return chunks

    def _transcribe_segment(self, segment):
        if segment is None or len(segment) == 0:
            return
        self._transcribing = True
        _push_js("window.receiveTranscript && window.receiveTranscript('', false)")
        try:
            model = self._get_whisper()
            segments, _ = model.transcribe(
                np.asarray(segment, dtype=np.float32).reshape(-1),
                beam_size=1,
                language="en",
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500),
            )
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as e:
            text = ""
            print(f"[GhostAPI] transcribe error: {e}", flush=True)
        finally:
            self._transcribing = False
        if text:
            _push_js(
                f"window.receiveTranscript && window.receiveTranscript({json.dumps(text)}, true)"
            )

    def _mic_loop(self):
        min_samples = SAMPLE_RATE
        max_samples = SAMPLE_RATE * 8
        silence_limit = 3
        threshold = 0.01
        silence_chunks = 0
        speech = False

        while self._mic_running:
            if self._transcribing:
                self._drain_queue()
                time.sleep(0.02)
                continue

            try:
                chunk = self._mic_queue.get(timeout=0.1)
            except Exception:
                chunk = None

            if chunk is None:
                if speech and len(self._mic_buffer) >= min_samples:
                    silence_chunks += 1
                else:
                    continue
            else:
                self._mic_buffer.append(chunk)
                rms = float(np.sqrt(np.mean(np.square(chunk))))
                if rms >= threshold:
                    speech = True
                    silence_chunks = 0
                elif speech:
                    silence_chunks += 1

            buffered = sum(len(c) for c in self._mic_buffer)
            should_flush = (
                speech and silence_chunks >= silence_limit and buffered >= min_samples
            ) or buffered >= max_samples
            if not should_flush:
                continue

            segment = np.concatenate(self._mic_buffer, axis=0) if self._mic_buffer else None
            self._mic_buffer = []
            silence_chunks = 0
            speech = False
            self._transcribe_segment(segment)

    def stop_mic(self):
        self._mic_running = False
        try:
            if self._mic_stream:
                self._mic_stream.stop()
                self._mic_stream.close()
        except Exception:
            pass
        self._mic_stream = None
        # Flush any remaining captured audio (Done button).
        try:
            leftovers = self._drain_queue()
            if leftovers:
                self._mic_buffer.extend(leftovers)
            buffered = sum(len(c) for c in self._mic_buffer)
            if buffered >= int(SAMPLE_RATE * 0.3):
                segment = np.concatenate(self._mic_buffer, axis=0)
                self._mic_buffer = []
                threading.Thread(target=self._transcribe_segment, args=(segment,), daemon=True).start()
            else:
                _push_js("window.receiveMicState && window.receiveMicState('empty')")
        except Exception as e:
            print(f"[GhostAPI] flush error: {e}", flush=True)
        _push_js("window.receiveMicState && window.receiveMicState('idle')")
        return True

    # -------------------------------------------------------------- Screen
    def _get_tesseract(self):
        """Configures and returns the tesseract command path, or None."""
        import shutil
        import pytesseract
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

    def _grab_region(self, region):
        """Captures a virtual-desktop region dict via mss and returns a PIL image."""
        import mss
        from PIL import Image
        with mss.mss() as sct:
            raw = sct.grab(region)
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    def _ocr_image(self, img):
        """Runs Tesseract OCR on a PIL image and returns trimmed text."""
        import pytesseract
        gray = img.convert("L")
        if gray.size[0] > 1920:
            ratio = 1920 / gray.size[0]
            gray = gray.resize((1920, max(1, int(gray.size[1] * ratio))))
        return pytesseract.image_to_string(gray).strip()

    def capture_region(self, region_json):
        """Captures the given region and returns its text (no screenshot saved)."""
        try:
            if not self._get_tesseract():
                _push_js("window.receiveScreenText && window.receiveScreenText('', 'Tesseract OCR is not installed')")
                return False
            region = json.loads(region_json) if region_json else None
            if not region:
                _push_js("window.receiveScreenText && window.receiveScreenText('', 'No region selected')")
                return False
            img = self._grab_region(region)
            text = self._ocr_image(img)
            _push_js(
                f"window.receiveScreenText && window.receiveScreenText({json.dumps(text)}, '')"
            )
        except Exception as e:
            print(f"[GhostAPI] capture_region error: {e}", flush=True)
            _push_js(f"window.receiveScreenText && window.receiveScreenText('', {json.dumps(str(e))})")
            return False
        return True

    def select_screen_region(self):
        """Opens a fullscreen overlay so the user can drag-select a region to read."""
        def _launch():
            try:
                from ghost_mode import RegionSelectorOverlay
            except Exception as e:
                print(f"[GhostAPI] overlay import failed: {e}", flush=True)
                _push_js(f"window.receiveScreenText && window.receiveScreenText('', {json.dumps('Selector unavailable: ' + str(e))})")
                return

            def _chosen(region):
                if not region:
                    _push_js("window.receiveScreenText && window.receiveScreenText('', '')")
                    return
                self.capture_region(json.dumps(region))

            overlay = RegionSelectorOverlay(_chosen)
            overlay.run()

        threading.Thread(target=_launch, daemon=True).start()
        return True

    # ------------------------------------------------------------------ TTS
    def speak(self, text):
        # TTS is optional; silently skip if speech synthesis is unavailable.
        return True

    # -------------------------------------------------------------- History
    def load_history(self):
        return _load_history()

    def add_history(self, title, preview, kind, icon):
        items = _load_history()
        items.insert(0, {
            "title": title,
            "preview": preview,
            "kind": kind,
            "icon": icon,
            "ts": int(time.time()),
        })
        _save_history(items)
        return items[0]

    def clear_history(self):
        _save_history([])
        return True

    def set_history(self, items_json):
        try:
            items = json.loads(items_json) if items_json else []
        except Exception:
            items = []
        _save_history(items)
        return True

    # -------------------------------------------------------------- Window
    def get_position(self):
        try:
            import webview
            if webview.windows:
                w = webview.windows[0]
                return [w.x, w.y]
        except Exception as e:
            print(f"[GhostAPI] get_position failed: {e}", flush=True)
        return [0, 0]

    def move_window(self, x, y):
        try:
            import webview
            if webview.windows:
                webview.windows[0].move(int(x), int(y))
        except Exception as e:
            print(f"[GhostAPI] move_window failed: {e}", flush=True)
        return True

    def minimize(self):
        try:
            import webview
            if webview.windows:
                webview.windows[0].minimize()
        except Exception as e:
            print(f"[GhostAPI] minimize failed: {e}", flush=True)
        return True

    def quit(self):
        try:
            self.stop_mic()
        except Exception:
            pass
        try:
            import webview
            if webview.windows:
                webview.windows[0].destroy()
        except Exception as e:
            print(f"[GhostAPI] quit failed: {e}", flush=True)
        return True