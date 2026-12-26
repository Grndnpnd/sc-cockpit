"""A touch monitor on the gaming PC: touching a browser window takes the keyboard and stick away from the game. So an invisible
sheet lies over the panel's window. It takes the touches, never becomes the active window, and hands them to the page."""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes

NOT_ACTIVE = 3  # the answer to "may this touch make you the active window?"
DOWN, MOVE, UP = (0x0246, 0x0201), (0x0245, 0x0200), (0x0247, 0x0202, 0x024C)  # touch and mouse; the last is a touch that was lost
AROUND, SHOW, HIDE, QUIT = 0x0113, 0x8001, 0x8002, 0x0012


class Sheet:
    """Over the window whose title starts with `title`. on_touch(x, y, down) gets the place in the page, in screen dots."""

    def __init__(self, title: str, on_touch):
        self.title, self.on_touch, self.window, self.pressed, self.wanted = title, on_touch, 0, False, False
        self.ready = threading.Event()
        if sys.platform == "win32":
            threading.Thread(target=self.run, daemon=True).start()
            self.ready.wait(3)

    def show(self, on: bool) -> None:
        if self.window:
            ctypes.windll.user32.PostMessageW(self.window, SHOW if on else HIDE, 0, 0)

    def close(self) -> None:
        if self.window:
            ctypes.windll.user32.PostThreadMessageW(self.thread, QUIT, 0, 0)

    # -- the rest runs in its own thread, which owns the sheet ------------------------------------------
    def run(self) -> None:
        user = self.user = ctypes.WinDLL("user32")
        user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # real dots, whatever the monitor's scaling
        answer = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user.DefWindowProcW.argtypes, user.DefWindowProcW.restype = answer._argtypes_, ctypes.c_ssize_t
        user.CreateWindowExW.restype = user.FindWindowExW.restype = user.GetWindow.restype = wintypes.HWND
        user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]

        class Kind(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("answer", answer), ("a", ctypes.c_int), ("b", ctypes.c_int), ("module", wintypes.HINSTANCE), ("icon", wintypes.HANDLE),
                        ("cursor", wintypes.HANDLE), ("brush", wintypes.HANDLE), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]
        self.answer = answer(self.message)
        name = f"SCCockpitSheet{id(self)}"
        user.RegisterClassW(ctypes.byref(Kind(answer=self.answer, name=name)))
        # Layered, nearly clear, not in the taskbar, never active.
        self.window = user.CreateWindowExW(0x00080000 | 0x08000000 | 0x00000080, name, "", 0x80000000, 0, 0, 1, 1, None, None, None, None)
        user.SetLayeredWindowAttributes(wintypes.HWND(self.window), 0, 1, 2)  # fully clear would let touches fall through
        self.thread = ctypes.windll.kernel32.GetCurrentThreadId()
        user.SetTimer(wintypes.HWND(self.window), 1, 200, None)
        self.ready.set()
        msg = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user.DispatchMessageW(ctypes.byref(msg))
        user.DestroyWindow(wintypes.HWND(self.window))
        user.UnregisterClassW(name, None)

    def message(self, window, what, w, l):
        if what in (0x0021, 0x024B):  # WM_MOUSEACTIVATE, WM_POINTERACTIVATE
            return NOT_ACTIVE
        if what in DOWN or what in UP or (what in MOVE and self.pressed):
            at = wintypes.POINT(ctypes.c_short(l & 0xFFFF).value, ctypes.c_short(l >> 16 & 0xFFFF).value)
            if what >= 0x0245:  # touches come in screen places
                self.user.ScreenToClient(wintypes.HWND(window), ctypes.byref(at))
            if what in DOWN:
                self.pressed = True
            if what in UP:
                if not self.pressed:
                    return 0
                self.pressed = False
            self.on_touch(at.x, at.y, self.pressed)
            return 0
        if what in (SHOW, HIDE, AROUND):
            if what != AROUND:
                self.wanted = what == SHOW
            self.follow()
            return 0
        return self.user.DefWindowProcW(window, what, w, l)

    def page(self) -> int:
        """The part of the browser's window that shows the page."""
        found, user = [], self.user

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(window, _):
            text = ctypes.create_unicode_buffer(len(self.title) + 1)
            if user.IsWindowVisible(wintypes.HWND(window)) and user.GetWindowTextW(wintypes.HWND(window), text, len(text)) and text.value == self.title:
                found.append(window)
            return not found
        user.EnumWindows(each, 0)
        self.browser = found[0] if found else 0
        return user.FindWindowExW(self.browser, None, "Chrome_RenderWidgetHostHWND", None) or 0 if found else 0

    def follow(self) -> None:
        """Keep it right over the page, and just above the browser: whatever covers the browser covers the sheet too."""
        user, page = self.user, self.page() if self.wanted else 0
        if not page or user.IsIconic(wintypes.HWND(self.browser)):
            user.ShowWindow(wintypes.HWND(self.window), 0)
            return
        r = wintypes.RECT()
        user.GetWindowRect(wintypes.HWND(page), ctypes.byref(r))
        above = user.GetWindow(self.browser, 3)
        flags = 0x0010 | 0x0040 | (0x0004 if above == self.window else 0)  # not active, shown, keep the order if it is right
        user.SetWindowPos(self.window, above, r.left, r.top, r.right - r.left, r.bottom - r.top, flags)
