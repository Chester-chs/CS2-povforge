"""Extend one WinForms WebView2 client's top edge into the Windows caption."""
import ctypes
from ctypes import wintypes
import json

from .single_instance import WM_RESTORE_TRAY


WM_NCCALCSIZE, WM_NCHITTEST, WM_NCDESTROY = 0x83, 0x84, 0x82
WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCMOUSELEAVE = 0xa0, 0xa1, 0xa2, 0x2a2
WM_LBUTTONUP, WM_CAPTURECHANGED = 0x202, 0x215
WM_WINDOWPOSCHANGED = 0x47
WM_SYSCOMMAND = 0x112
SWP_FRAMECHANGED = 0x20
FRAME_FLAGS = SWP_FRAMECHANGED | 0x01 | 0x02 | 0x04 | 0x10
COMMANDS = {'minimize': 0xf020, 'maximize': 0xf030, 'restore': 0xf120, 'close': 0xf060}
MESSAGE_PREFIX = 'povforge:window:'


class MouseTracking(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('hwnd', wintypes.HWND), ('timeout', wintypes.DWORD)]


class DesktopFrame:
    def __init__(self, window, url):
        self.window, self.url = window, url
        self.active = False
        self.hwnd = None
        self.normal = True
        self.minimized = False
        self.normal_size = None
        self.maximized = None
        self.max_hit = None
        self.max_hit_visible = False
        self.hover = False
        self.max_pressed = False
        self.restore_tray = None

    def attach(self):
        """Called by pywebview's synchronous before_show event on the owning UI thread."""
        form = self.window.native
        self.view = form.browser.webview
        self.hwnd = form.Handle.ToInt64()
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.com = ctypes.WinDLL('comctl32', use_last_error=True)
        self.dwm = ctypes.WinDLL('dwmapi', use_last_error=True)
        self.dwm.DwmSetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        callback = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                     wintypes.LPARAM, ctypes.c_size_t, ctypes.c_size_t)
        self.proc = callback(self._wndproc)
        self.com.SetWindowSubclass.argtypes = (wintypes.HWND, callback, ctypes.c_size_t, ctypes.c_size_t)
        self.com.RemoveWindowSubclass.argtypes = (wintypes.HWND, callback, ctypes.c_size_t)
        self.com.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        self.com.DefSubclassProc.restype = ctypes.c_ssize_t
        self.user.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                            ctypes.c_int, ctypes.c_int, wintypes.UINT)
        self.user.GetDpiForWindow.argtypes = (wintypes.HWND,)
        self.user.IsZoomed.argtypes = (wintypes.HWND,)
        self.user.IsIconic.argtypes = (wintypes.HWND,)
        self.user.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        self.user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        self.user.CreateWindowExW.argtypes = (
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
            wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p)
        self.user.CreateWindowExW.restype = wintypes.HWND
        self.user.SetLayeredWindowAttributes.argtypes = (wintypes.HWND, wintypes.DWORD, wintypes.BYTE, wintypes.DWORD)
        self.user.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        self.user.SetCapture.argtypes = (wintypes.HWND,)
        self.user.SetCapture.restype = wintypes.HWND
        self.user.ReleaseCapture.argtypes = ()
        self.user.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
        self.user.SendMessageW.argtypes = self.user.PostMessageW.argtypes
        self.user.SendMessageW.restype = ctypes.c_ssize_t
        self.user.GetClientRect.argtypes = self.user.GetWindowRect.argtypes
        if not self.com.SetWindowSubclass(self.hwnd, self.proc, 1, 0):
            return
        self.view.CoreWebView2InitializationCompleted += self._initialized
        if self.view.CoreWebView2 is not None:
            self._initialize_core(self.view.CoreWebView2)

    def _wndproc(self, hwnd, msg, wp, lp, subclass, ref):
        if msg == WM_RESTORE_TRAY and hwnd == self.hwnd and self.restore_tray:
            self.restore_tray()
            return 0
        if msg == WM_NCDESTROY:
            self.com.RemoveWindowSubclass(hwnd, self.proc, subclass)
            if hwnd == self.max_hit:
                self.max_hit = None
                self.max_hit_visible = self.hover = self.max_pressed = False
                return self.com.DefSubclassProc(hwnd, msg, wp, lp)
            self.active = False
        if hwnd == self.max_hit:
            if msg == WM_NCHITTEST:
                return 9  # HTMAXBUTTON, used by Windows 11's Snap layout flyout
            if msg == WM_NCMOUSEMOVE:
                if not self.hover:
                    self._max_hover(True)
                    tracking = MouseTracking(ctypes.sizeof(MouseTracking), 0x12, hwnd, 0)  # LEAVE | NONCLIENT
                    self.user.TrackMouseEvent(ctypes.byref(tracking))
                # The shell associates its hover affordance with a top-level window.
                self.user.SendMessageW(self.hwnd, msg, wp, lp)
            elif msg == WM_NCMOUSELEAVE:
                self._max_hover(False)
                self.user.SendMessageW(self.hwnd, msg, wp, lp)
            elif msg == WM_NCLBUTTONDOWN:
                self.max_pressed = True
                self.user.SetCapture(hwnd)
                return 0
            elif msg in (WM_LBUTTONUP, WM_NCLBUTTONUP) and self.max_pressed:
                self.max_pressed = False
                self.user.ReleaseCapture()
                rect, cursor = wintypes.RECT(), wintypes.POINT()
                self.user.GetWindowRect(hwnd, ctypes.byref(rect))
                self.user.GetCursorPos(ctypes.byref(cursor))
                if rect.left <= cursor.x < rect.right and rect.top <= cursor.y < rect.bottom:
                    action = 'restore' if self.user.IsZoomed(self.hwnd) else 'maximize'
                    self.user.PostMessageW(self.hwnd, WM_SYSCOMMAND, COMMANDS[action], 0)
                return 0
            elif msg == WM_CAPTURECHANGED:
                self.max_pressed = False
            return self.com.DefSubclassProc(hwnd, msg, wp, lp)
        if self.active and msg == WM_WINDOWPOSCHANGED:
            iconic = bool(self.user.IsIconic(hwnd))
            normal = not (self.user.IsZoomed(hwnd) or iconic)
            restoring = normal and not self.normal
            from_minimized = self.minimized
            self.normal, self.minimized = normal, iconic
            intended = wintypes.RECT()
            if normal:
                self.user.GetWindowRect(hwnd, ctypes.byref(intended))
            if restoring:
                # USER32 has already placed the window at its restore rectangle.
                # WinForms subsequently adds the hidden standard caption height
                # to its saved client size. Keep the system's target size.
                w, h = intended.right - intended.left, intended.bottom - intended.top
                if from_minimized and self.normal_size:
                    # WinForms may initially restore a minimized window to its
                    # minimum size or re-add the caption before this message.
                    w, h = self.normal_size
                result = self.com.DefSubclassProc(hwnd, msg, wp, lp)
                actual = wintypes.RECT()
                self.user.GetWindowRect(hwnd, ctypes.byref(actual))
                if (w, h) != (actual.right - actual.left, actual.bottom - actual.top):
                    self.user.SetWindowPos(hwnd, None, 0, 0, w, h, 0x16)
                return result
            if normal:
                self.normal_size = (intended.right - intended.left, intended.bottom - intended.top)
        if self.active and msg == WM_NCCALCSIZE and wp:
            # Let Windows keep its real resizing margins and its maximized monitor
            # work area (including a taskbar on any side). Remove only the caption.
            rect = wintypes.RECT.from_address(lp)
            top = rect.top
            self.com.DefSubclassProc(hwnd, msg, wp, lp)
            dpi = self.user.GetDpiForWindow(hwnd)
            if self.user.IsZoomed(hwnd):
                rect.top -= self.user.GetSystemMetricsForDpi(4, dpi)  # SM_CYCAPTION
            else:
                rect.top = top + 1  # native top resize edge
            return 0
        if self.active and msg == WM_NCHITTEST:
            rect = wintypes.RECT()
            self.user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            x, y = ctypes.c_short(lp & 0xffff).value, ctypes.c_short((lp >> 16) & 0xffff).value
            if not self.user.IsZoomed(hwnd) and y == rect.top:
                return 12  # HTTOP
            if self.max_hit and self.max_hit_visible:
                self.user.GetWindowRect(self.max_hit, ctypes.byref(rect))
                if rect.left <= x < rect.right and rect.top <= y < rect.bottom:
                    return 9
        return self.com.DefSubclassProc(hwnd, msg, wp, lp)

    def _max_hover(self, enabled):
        self.hover = enabled
        if self.active:
            value = 'true' if enabled else 'false'
            self.core.ExecuteScriptAsync("document.documentElement.toggleAttribute('data-max-hover'," + value + ")")

    def _position_max_hit(self, *_):
        # A windowed WebView2 owns its own child HWND. Windows cannot hit-test the
        # host form through it. Put a nearly transparent input window directly over
        # the HTML maximize button while letting WebView2 draw its glyph and glass.
        if not self.active or self.core.ContainsFullScreenElement:
            self.max_hit_visible = False
            if self.max_hit:
                self.user.ShowWindow(self.max_hit, 0)
                if self.hover:
                    self._max_hover(False)
                if self.max_pressed:
                    self.max_pressed = False
                    self.user.ReleaseCapture()
            return
        if not self.max_hit:
            overlay = self.user.CreateWindowExW(0x80000, 'STATIC', '', 0x44000000,
                                                0, 0, 1, 1, self.hwnd, None, None, None)
            if not overlay:
                return
            if not (self.user.SetLayeredWindowAttributes(overlay, 0, 1, 2)
                    and self.com.SetWindowSubclass(overlay, self.proc, 2, 0)):
                self.user.DestroyWindow(wintypes.HWND(overlay))
                return
            self.max_hit = overlay
        rect = wintypes.RECT()
        self.user.GetClientRect(self.hwnd, ctypes.byref(rect))
        scale = self.user.GetDpiForWindow(self.hwnd) / 96 * self.view.ZoomFactor
        # WindowControlsOverlay is absent from the packaged WebView2 SDK. Use the
        # same CSS dimensions as .window-buttons and --caption-height.
        left, right = rect.right - round(92 * scale), rect.right - round(46 * scale)
        self.max_hit_visible = bool(self.user.SetWindowPos(
            self.max_hit, 0, left, 0, right - left, round(38 * scale), 0x50))

    def _initialized(self, sender, args):
        if args.IsSuccess:
            self._initialize_core(sender.CoreWebView2)

    def _initialize_core(self, core):
        if getattr(self, 'core', None) is not None:
            return
        try:
            core.Settings.IsNonClientRegionSupportEnabled = True
        except Exception:
            return  # Old runtime: leave Windows in charge of the full frame.
        self.core = core
        core.ContainsFullScreenElementChanged += self._position_max_hit
        self.view.ZoomFactorChanged += self._position_max_hit
        self.view.NavigationStarting += self._starting
        self.view.NavigationCompleted += self._loaded
        self.window.native.Resize += self._resized
        # Route our three messages separately from pywebview's JSON RPC. The
        # standard WinForms bridge handles all its original messages unchanged.
        self._pywebview_message = self.window.native.browser.on_script_notify
        self.view.WebMessageReceived -= self._pywebview_message
        self.view.WebMessageReceived += self._message

    def _set_active(self, active):
        if self.active != active:
            self.active = active
            self.maximized = None
            rounding = wintypes.DWORD(2 if active else 0)  # DWMWCP_ROUND / DEFAULT
            self.dwm.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(rounding), ctypes.sizeof(rounding))
            self.user.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, FRAME_FLAGS)
            self._position_max_hit()

    def _starting(self, sender, args):
        self._set_active(False)

    def _loaded(self, sender, args):
        if not args.IsSuccess or str(self.core.Source) != self.url:
            return
        from System import Action, String
        from System.Threading.Tasks import Task, TaskScheduler
        # Only take over when this exact app root contains its HTML controls.
        # A failed page or a fallback document retains the system caption.
        script = '''
        (() => {
          if (!document.querySelector('[data-window-titlebar][data-controls-ready]')) return false;
          window.povforgeWindowAction = action => window.chrome.webview.postMessage('povforge:window:' + action);
          document.documentElement.setAttribute('data-native-frame', '');
          return true;
        })()
        '''
        def applied(task):
            if not task.IsFaulted and not task.IsCanceled and task.Result == 'true' and str(self.core.Source) == self.url:
                self._set_active(True)
                self._resized(None, None)
        self.core.ExecuteScriptAsync(script).ContinueWith(Action[Task[String]](applied),
                                                         TaskScheduler.FromCurrentSynchronizationContext())

    def _resized(self, *_):
        if self.active and str(self.core.Source) == self.url:
            self._position_max_hit()
            maximized = bool(self.user.IsZoomed(self.hwnd))
            if self.maximized != maximized:
                self.maximized = maximized
                value = 'true' if maximized else 'false'
                self.core.ExecuteScriptAsync("document.documentElement.toggleAttribute('data-window-maximized'," + value + ")")

    def _message(self, sender, args):
        raw = args.WebMessageAsJson
        if not raw.startswith('"' + MESSAGE_PREFIX):
            self._pywebview_message(sender, args)
            return
        if self.active and str(args.Source) == self.url and str(self.core.Source) == self.url:
            action = json.loads(raw)[len(MESSAGE_PREFIX):]
            if action in ('minimize', 'maximize', 'close'):
                if action == 'maximize' and self.user.IsZoomed(self.hwnd):
                    action = 'restore'
                self.user.PostMessageW(self.hwnd, WM_SYSCOMMAND, COMMANDS[action], 0)
