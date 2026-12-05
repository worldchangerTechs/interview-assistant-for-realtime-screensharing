import mss
import mss.tools
from PIL import Image
import pytesseract
from config import SCREEN_REGION

class ScreenEngine:
    def __init__(self):
        self.sct = mss.mss()

    def _get_monitor(self):
        if SCREEN_REGION:
            return SCREEN_REGION
        # Default to primary monitor
        return self.sct.monitors[1]

    def capture_screen(self):
        """Captures the screen and returns a PIL Image."""
        monitor = self._get_monitor()
        img = self.sct.grab(monitor)
        return Image.frombytes("RGB", img.size, img.bgra, "raw", "BGRX")

    def get_screen_text(self):
        """Captures the screen and extracts text using OCR."""
        try:
            img = self.capture_screen()
            # Preprocessing: Grayscale and resize for better OCR
            img = img.convert('L')
            # Resize if too large (OCR is slow on high-res)
            if img.size[0] > 1920:
                img = img.resize((1920, int(img.size[1] * 1920 / img.size[0])))
            
            text = pytesseract.image_to_string(img)
            return text.strip()
        except Exception as e:
            print(f"Screen OCR error: {e}")
            return ""

    def trigger_native_snip(self):
        """Triggers the native Windows Snipping Tool."""
        import subprocess
        try:
            subprocess.Popen('snippingtool')
        except Exception as e:
            print(f"Failed to trigger snipping tool: {e}")