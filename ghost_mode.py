import ctypes
from ctypes import wintypes
import tkinter as tk
import threading
import time

# Windows API Constants
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FLAGS = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

LWA_ALPHA = 2

# Excludes a window from screen capture (screen share / screenshots) while
# keeping it visible on the local physical display. Windows 10 2004+.
WDA_EXCLUDEFROMCAPTURE = 0x00000011

# Virtual Desktop API (Windows 10/11)
try:
    class IVirtualDesktopManager(ctypes.ComtypesMetaClass):
        _iid_ = ctypes.CGUID("{AA509086-5CA9-4C25-8F95-589D3C07B48A}")
        _methods_ = (
            ('GetDesktopID', ctypes.c_void_p(ctypes.POINTER(ctypes.c_void_p))),
            ('FindDesktop', ctypes.c_void_p(ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p))),
            ('IsWindowOnCurrentDesktop', ctypes.c_void_p(ctypes.c_void_p, ctypes.POINTER(ctypes.c_bool))),
            ('GetWindowDesktopId', ctypes.c_void_p(ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))),
            ('MoveWindowToDesktop', ctypes.c_void_p(ctypes.c_void_p, ctypes.c_void_p)),
            ('GetDesktops', ctypes.c_void_p(ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))),
            ('GetDesktopsFromWindow', ctypes.c_void_p(ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))),
            ('GetCurrentDesktop', ctypes.c_void_p(ctypes.POINTER(ctypes.c_void_p))),
            ('GetDesktopSwitchingState', ctypes.c_void_p(ctypes.POINTER(ctypes.c_bool))),
            ('BeginAdaptiveCard', ctypes.c_void_p(ctypes.c_void_p)),
            ('EndAdaptiveCard', ctypes.c_void_p),
            ('IsWindowOnDesktop', ctypes.c_void_p(ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_bool))),
        )
except Exception:
    IVirtualDesktopManager = None

class RegionSelectorOverlay:
    """Fullscreen borderless overlay to drag-select a screen region for OCR.
    Sends the chosen region dict (left/top/width/height) to on_done(region)."""

    def __init__(self, on_done):
        self.on_done = on_done
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.30)
        self.root.configure(bg="black")

        # Cover the full virtual desktop (all monitors).
        self.vx = 0
        self.vy = 0
        try:
            import ctypes
            SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
            SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79
            u = ctypes.windll.user32
            self.vx = u.GetSystemMetrics(SM_XVIRTUALSCREEN)
            self.vy = u.GetSystemMetrics(SM_YVIRTUALSCREEN)
            self.vw = u.GetSystemMetrics(SM_CXVIRTUALSCREEN)
            self.vh = u.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        except Exception:
            self.vw = self.root.winfo_screenwidth()
            self.vh = self.root.winfo_screenheight()
        self.root.geometry(f"{self.vw}x{self.vh}+{self.vx}+{self.vy}")

        self.canvas = tk.Canvas(self.root, highlightthickness=0, cursor="crosshair", bg="black")
        self.canvas.pack(fill="both", expand=True)

        self.start = None
        self.rect = None
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.root.bind("<Escape>", lambda e: self._finish(None))

        hint = tk.Label(
            self.root,
            text="Drag to select the question area  •  Esc = Cancel",
            font=("Segoe UI", 11, "bold"),
            bg="#111111", fg="#FACC15", padx=14, pady=6,
        )
        hint.place(relx=0.5, y=16, anchor="n")

    def _press(self, e):
        self.start = (e.x, e.y)
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="#FACC15", width=2)

    def _drag(self, e):
        if self.rect:
            self.canvas.coords(self.rect, self.start[0], self.start[1], e.x, e.y)

    def _release(self, e):
        x1, y1 = self.start
        x2, y2 = e.x, e.y
        left, top = min(x1, x2), min(y1, y2)
        w, h = abs(x2 - x1), abs(y2 - y1)
        if w < 8 or h < 8:
            self._finish(None)
            return
        region = {"left": self.vx + left, "top": self.vy + top, "width": w, "height": h}
        self._finish(region)

    def _finish(self, region):
        try:
            self.root.destroy()
        except Exception:
            pass
        if self.on_done:
            self.on_done(region)

    def run(self):
        self.root.mainloop()


class GhostMode:
    """
    Manages the 'Ghost' behavior of the Interview Assistant window.
    Ensures it stays on top, is semi-transparent, and can be toggled 
    for 'peeking' without disrupting the screen share.
    """
    def __init__(self, tk_root):
        self.root = tk_root
        self.hwnd = None
        self.is_ghosted = True  # True = Visible but Ghosted (Topmost/Transparent)
        self.is_hidden = False  # True = Completely Hidden
        self.alpha_value = 230  # 0-255 (255 is fully opaque)
        self.current_desktop_id = None  # Virtual Desktop the window is bound to

        # Wait for the window to be fully realized
        self.root.after(100, self._init_windows_api)

    def _init_windows_api(self):
        """Initializes Windows API handles and styles."""
        try:
            # Get the window handle
            self.hwnd = int(self.root.wm_frame(), 16)
            
            # Set initial styles
            self._apply_styles()
            self._set_alpha(self.alpha_value)
            self.set_topmost(True)
            self.enable_capture_exclusion()
            
            print(f"[GhostMode] Initialized. HWND: {self.hwnd}")
        except Exception as e:
            print(f"[GhostMode] Error initializing: {e}")

    def _apply_styles(self):
        """Applies layered and tool window styles."""
        if not self.hwnd: return
        
        # Get current extended style
        ex_style = ctypes.windll.user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        
        # Add Layered and Tool Window styles
        # Tool Window prevents it from appearing in the Taskbar
        ex_style |= WS_EX_LAYERED
        ex_style |= WS_EX_TOOLWINDOW
        ex_style |= WS_EX_NOACTIVATE # Prevents it from stealing focus
        
        ctypes.windll.user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex_style)

    def _set_alpha(self, alpha):
        """Sets window transparency (0-255)."""
        if not self.hwnd: return
        ctypes.windll.user32.SetLayeredWindowAttributes(self.hwnd, 0, alpha, LWA_ALPHA)

    def set_topmost(self, topmost=True):
        """Sets window to always on top."""
        if not self.hwnd: return
        hwnd_insert_after = HWND_TOPMOST if topmost else HWND_NOTOPMOST
        ctypes.windll.user32.SetWindowPos(self.hwnd, hwnd_insert_after, 0, 0, 0, 0, SWP_FLAGS)

    def toggle_visibility(self):
        """
        Toggles the window between 'Ghosted' (Visible) and 'Hidden' (Invisible).
        This is your 'Peek' hotkey action.
        """
        if self.is_hidden:
            self._show_window()
        else:
            self._hide_window()

    def _show_window(self):
        """Makes the window visible with ghost settings."""
        self.is_hidden = False
        self.is_ghosted = True
        self._set_alpha(self.alpha_value)
        self.set_topmost(True)
        # Ensure it's not transparent to mouse clicks
        ex_style = ctypes.windll.user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        ex_style &= ~WS_EX_TRANSPARENT
        ctypes.windll.user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex_style)
        print("[GhostMode] Window Visible (Ghosted)")

    def _hide_window(self):
        """Hides the window completely."""
        self.is_hidden = True
        self.is_ghosted = False
        # Set alpha to 0 to make it invisible
        self._set_alpha(0)
        print("[GhostMode] Window Hidden")

    def set_alpha(self, alpha):
        """Manually sets the alpha level (0-255)."""
        self.alpha_value = alpha
        self._set_alpha(alpha)

    def pulse(self, duration=2.0, pulse_alpha=128):
        """
        Pulses the window transparency to draw attention without being distracting.
        Useful when a new answer is generated.
        """
        def _pulse():
            if self.is_hidden: return
            initial_alpha = self.alpha_value
            self._set_alpha(pulse_alpha)
            time.sleep(duration / 2)
            self._set_alpha(initial_alpha)
            
        threading.Thread(target=_pulse, daemon=True).start()

    def _get_virtual_desktop_manager(self):
        """Returns a live IVirtualDesktopManager COM pointer, or None if unavailable."""
        if IVirtualDesktopManager is None:
            return None
        try:
            import comtypes.client
            return comtypes.client.CreateObject(IVirtualDesktopManager)
        except Exception as e:
            print(f"[GhostMode] Virtual Desktop unavailable: {e}")
            return None

    def get_current_desktop_id(self):
        """Returns the active virtual desktop id, or None."""
        manager = self._get_virtual_desktop_manager()
        if not manager:
            return None
        try:
            desktop_id = ctypes.c_void_p()
            manager.GetCurrentDesktop(ctypes.byref(desktop_id))
            self.current_desktop_id = desktop_id
            return desktop_id
        except Exception as e:
            print(f"[GhostMode] GetCurrentDesktop failed: {e}")
            return None

    def move_window_to_current_desktop(self):
        """Moves the assistant window onto the currently active virtual desktop."""
        if not self.hwnd:
            return False
        manager = self._get_virtual_desktop_manager()
        if not manager:
            return False
        try:
            desktop_id = self.get_current_desktop_id()
            if not desktop_id:
                return False
            manager.MoveWindowToDesktop(self.hwnd, desktop_id)
            print("[GhostMode] Window moved to current desktop")
            return True
        except Exception as e:
            print(f"[GhostMode] MoveWindowToDesktop failed: {e}")
            return False

    def is_window_on_current_desktop(self):
        """Returns True if the window is on the active virtual desktop."""
        if not self.hwnd:
            return False
        manager = self._get_virtual_desktop_manager()
        if not manager:
            return False
        try:
            on_desktop = ctypes.c_bool(False)
            manager.IsWindowOnCurrentDesktop(self.hwnd, ctypes.byref(on_desktop))
            return bool(on_desktop.value)
        except Exception as e:
            print(f"[GhostMode] IsWindowOnCurrentDesktop failed: {e}")
            return False

    def hide_from_screen_share(self):
        """Binds the window to the active virtual desktop so it stays off the shared view."""
        return self.move_window_to_current_desktop()

    def enable_capture_exclusion(self):
        """
        Hides the window from screen sharing / screenshots on ANY platform
        (Zoom, Teams, Meet, Discord, OBS, etc.) while it stays visible on
        your own screen, even when it is the active window.
        Uses SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE).
        """
        if not self.hwnd:
            return False
        try:
            ok = ctypes.windll.user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)
            if ok:
                print("[GhostMode] Capture exclusion ENABLED (invisible to screen share)")
            else:
                print("[GhostMode] SetWindowDisplayAffinity failed (needs Windows 10 2004+)")
            return bool(ok)
        except Exception as e:
            print(f"[GhostMode] enable_capture_exclusion error: {e}")
            return False

    def disable_capture_exclusion(self):
        """Reverts to normal capture behavior (window becomes shareable again)."""
        if not self.hwnd:
            return False
        try:
            WDA_NONE = 0x0
            ok = ctypes.windll.user32.SetWindowDisplayAffinity(self.hwnd, WDA_NONE)
            print("[GhostMode] Capture exclusion DISABLED (window is shareable)")
            return bool(ok)
        except Exception as e:
            print(f"[GhostMode] disable_capture_exclusion error: {e}")
            return False

    def destroy(self):
        """Cleans up on exit."""
        if self.hwnd:
            # Remove layered style on exit to prevent issues
            ex_style = ctypes.windll.user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
            ex_style &= ~WS_EX_LAYERED
            ctypes.windll.user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex_style)


# ==============================================================================
# Standalone launcher: `python ghost_mode.py`
# Renders ghost_ui.html in a frameless, transparent, always-on-top window and
# applies capture exclusion so it is invisible to screen sharing.
# ==============================================================================
if __name__ == "__main__":
    import os

    _HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ghost_ui.html")
    _WINDOW_TITLE = "intASS — Unified Desktop Assistant"
    _user32 = ctypes.windll.user32
    GetWindowThreadProcessId = _user32.GetWindowThreadProcessId

    def _find_hwnd_by_title(title):
        found = {"hwnd": None}
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _cb(hwnd, _lparam):
            if not _user32.IsWindowVisible(hwnd):
                return True
            length = _user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title:
                found["hwnd"] = hwnd
                return False
            return True

        _user32.EnumWindows(proc_type(_cb), None)
        return found["hwnd"]

    def _find_hwnd_by_pid(pid):
        found = {"hwnd": None}
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _cb(hwnd, _lparam):
            if not _user32.IsWindowVisible(hwnd):
                return True
            wpid = ctypes.c_ulong()
            GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                found["hwnd"] = hwnd
                return False
            return True

        _user32.EnumWindows(proc_type(_cb), None)
        return found["hwnd"]

    def _apply_capture_exclusion(title):
        pid = os.getpid()
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        for _ in range(80):
            targets = []

            def _cb(hwnd, _lparam):
                if not _user32.IsWindowVisible(hwnd):
                    return True
                wpid = ctypes.c_ulong()
                GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid:
                    length = _user32.GetWindowTextLengthW(hwnd)
                    buf = ctypes.create_unicode_buffer(length + 1) if length else None
                    if buf:
                        _user32.GetWindowTextW(hwnd, buf, length + 1)
                        targets.append((hwnd, buf.value))
                    else:
                        targets.append((hwnd, ""))
                return True

            _user32.EnumWindows(proc_type(_cb), None)
            if targets:
                for hwnd, t in targets:
                    ok = _user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
                    safe = t.encode("ascii", "replace").decode("ascii")
                    print(f"[GhostMode] hwnd={hwnd} title='{safe}' capture_exclusion={'ON' if ok else 'FAILED'}", flush=True)
                return
            time.sleep(0.25)
        print("[GhostMode] Could not locate window to exclude from capture.", flush=True)

    try:
        import webview
    except ImportError:
        print("[GhostMode] pywebview is required. Install it with: pip install pywebview", flush=True)
    else:
        try:
            _user32.SetProcessDPIAware()
        except Exception:
            pass
        from ghost_backend import GhostApi
        _api = GhostApi()
        threading.Thread(target=_apply_capture_exclusion, args=(_WINDOW_TITLE,), daemon=True).start()
        webview.create_window(
            title=_WINDOW_TITLE,
            url=_HTML_PATH,
            frameless=True,
            easy_drag=False,
            on_top=True,
            transparent=True,
            width=400,
            height=560,
            js_api=_api,
        )
        webview.start()