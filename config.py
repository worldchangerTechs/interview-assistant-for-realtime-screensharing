import os

# --- API Configuration ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "sk-your-api-key-here")
LLM_MODEL = "gpt-4o"

# --- Audio Configuration ---
SAMPLE_RATE = 16000
CHUNK_SIZE = 1024
CHANNELS = 1

# --- Transcription Configuration ---
WHISPER_MODEL_SIZE = "large-v3"  # Options: tiny, base, small, medium, large-v3
WHISPER_DEVICE = "auto"          # 'auto', 'cuda', 'cpu'
WHISPER_COMPUTE_TYPE = "auto"    # 'auto', 'int8', 'float16'

# --- Screen Configuration ---
SCREEN_REGION = None             # None for full screen, or (left, top, width, height)

# --- UI Configuration ---
UI_WIDTH = 800
UI_HEIGHT = 600
UI_POSITION = (50, 50)           # (x, y)
UI_ALPHA = 0.85                  # Opacity (0.0 to 1.0)
UI_TOPMOST = True

# --- Hotkeys ---
HOTKEY_TOGGLE_LISTENING = "f9"
HOTKEY_TRIGGER_SNIP = "f10"
HOTKEY_CLEAR_CONTEXT = "f11"
HOTKEY_EXIT = "f12"