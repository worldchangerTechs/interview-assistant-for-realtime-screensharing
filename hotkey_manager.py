import keyboard
import threading

class HotkeyManager:
    def __init__(self):
        self._callbacks = {}
        self._running = True

    def register(self, hotkey, callback):
        """Registers a hotkey with a callback function."""
        self._callbacks[hotkey] = callback

    def start(self):
        """Starts listening for hotkeys in a background thread."""
        def _listen():
            while self._running:
                # Check for pressed hotkeys
                for hotkey, callback in self._callbacks.items():
                    if keyboard.is_pressed(hotkey):
                        callback()
                        # Debounce: wait until key is released
                        while keyboard.is_pressed(hotkey):
                            pass
                import time
                time.sleep(0.05)

        threading.Thread(target=_listen, daemon=True).start()

    def stop(self):
        self._running = False