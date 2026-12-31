"""Owned War3 window guard and client-area PNG capture. Win32 loads on entry only."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import ExitStack
from pathlib import Path
import struct
import subprocess
import threading
import zlib

SW_SHOWNOACTIVATE = 4
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
HWND_BOTTOM = 1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 1, 2, 16
WM_ACTIVATEAPP = 0x001C
PRINT_FLAGS = 2 | 1


def _win32():
    user, gdi = c.WinDLL("user32", use_last_error=True), c.WinDLL("gdi32", use_last_error=True)
    # HWND, HDC and HGDIOBJ are pointer-sized even for a 32-bit target.
    h, i, d = c.c_void_p, c.c_int, w.DWORD
    user.callback = c.WINFUNCTYPE(i, h, c.c_ssize_t)
    for lib, signatures in (
        (user, dict(EnumWindows=(i, user.callback, c.c_ssize_t),
                    GetWindowThreadProcessId=(d, h, c.POINTER(d)),
                    IsWindowVisible=(i, h), GetForegroundWindow=(h,),
                    SetForegroundWindow=(i, h), GetWindowLongW=(i, h, i),
                    SetWindowLongW=(i, h, i, i), SetWindowPos=(i, h, h, i, i, i, i, d),
                    PostMessageW=(i, h, d, c.c_size_t, c.c_ssize_t),
                    GetClientRect=(i, h, c.POINTER(w.RECT)), PrintWindow=(i, h, h, d))),
        (gdi, dict(CreateCompatibleDC=(h, h), DeleteDC=(i, h),
                   CreateDIBSection=(h, h, h, d, c.POINTER(h), h, d),
                   SelectObject=(h, h, h), DeleteObject=(i, h), GdiFlush=(i,))),
    ):
        for name, (result, *params) in signatures.items():
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, params
    return user, gdi


def _png(width, height, bgra):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = bytearray()
    for offset in range(0, len(bgra), width * 4):
        line = bgra[offset:offset + width * 4]
        rgb = bytearray(width * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
        rows.append(0)
        rows.extend(rgb)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class BackgroundWar3Runner:
    def __init__(self, exe, map_path=None, timeout_sec=20):
        self.exe = Path(exe)
        self.map_path = map_path
        self.timeout = timeout_sec
        self.proc = self.thread = self.hwnd = self.error = None
        self.stop = threading.Event()
        self.ready = threading.Event()

    def _owned(self, hwnd):
        pid = w.DWORD()
        return bool(hwnd and self.proc and self.user.GetWindowThreadProcessId(hwnd, c.byref(pid))
                    and pid.value == self.proc.pid and self.proc.poll() is None)

    def _guard(self):
        try:
            while not self.stop.is_set():
                if self.proc.poll() is not None:
                    raise RuntimeError("War3 exited")
                windows = []

                @self.user.callback
                def collect(hwnd, _):
                    if self._owned(hwnd):
                        windows.append(hwnd)
                    return True

                if not self.user.EnumWindows(collect, 0):
                    raise c.WinError(c.get_last_error())
                target, largest = None, 0
                u = self.user
                for hwnd in windows:
                    if not self._owned(hwnd):
                        continue
                    if u.GetForegroundWindow() == hwnd:
                        if not self.prev_fg or not u.SetForegroundWindow(self.prev_fg):
                            raise RuntimeError("Cannot restore foreground window")
                    style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
                    if not style & WS_EX_NOACTIVATE:
                        u.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE)
                        if not u.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_NOACTIVATE:
                            raise RuntimeError("Cannot set WS_EX_NOACTIVATE")
                    if u.IsWindowVisible(hwnd):
                        if not u.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0,
                                              SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
                            raise c.WinError(c.get_last_error())
                        rect = w.RECT()
                        if u.GetClientRect(hwnd, c.byref(rect)) and rect.right * rect.bottom > largest:
                            target, largest = hwnd, rect.right * rect.bottom
                if target and target != self.hwnd:
                    if not u.PostMessageW(target, WM_ACTIVATEAPP, 1, 0):
                        raise c.WinError(c.get_last_error())
                self.hwnd = target
                if self.is_war3_in_background():
                    self.ready.set()
                self.stop.wait(.025)
        except Exception as exc:
            self.error = exc
            self.ready.set()

    def is_war3_in_background(self) -> bool:
        return bool(not self.error and self._owned(self.hwnd)
                    and not self._owned(self.user.GetForegroundWindow()))

    def __enter__(self):
        if self.proc or self.stop.is_set() or not 0 < self.timeout <= 120:
            raise ValueError("Invalid runner state or timeout")
        if not self.exe.is_absolute() or self.exe.name.lower() != "war3.exe":
            raise ValueError("Expected absolute War3.exe path")
        self.user, self.gdi = _win32()
        args = [str(self.exe), "-window"]
        if self.map_path:
            args.extend(["-loadfile", str(self.map_path)])
        startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,
                                         wShowWindow=SW_SHOWNOACTIVATE)
        self.prev_fg = self.user.GetForegroundWindow()
        if not self.prev_fg:
            raise RuntimeError("No foreground window to restore")
        try:
            self.proc = subprocess.Popen(args, cwd=self.exe.parent, startupinfo=startup,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
            self.thread = threading.Thread(target=self._guard, daemon=True)
            self.thread.start()
            if not self.ready.wait(self.timeout):
                raise TimeoutError("War3 window timeout")
            if self.error:
                raise self.error
            return self
        except BaseException:
            self.close()
            raise

    def capture(self):
        hwnd = self.hwnd
        if not self.is_war3_in_background() or not self._owned(hwnd):
            raise RuntimeError("No background War3 window")
        rect = w.RECT()
        if not self.user.GetClientRect(hwnd, c.byref(rect)):
            raise c.WinError(c.get_last_error())
        width, height = rect.right, rect.bottom
        if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 16777216):
            raise ValueError("Invalid client area")
        info = struct.pack("<IiiHH6I", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        g = self.gdi
        with ExitStack() as stack:
            dc = g.CreateCompatibleDC(None)
            if not dc:
                raise c.WinError(c.get_last_error())
            stack.callback(g.DeleteDC, dc)
            bits = c.c_void_p()
            bitmap = g.CreateDIBSection(dc, info, 0, c.byref(bits), None, 0)
            if not bitmap:
                raise c.WinError(c.get_last_error())
            stack.callback(g.DeleteObject, bitmap)
            if not bits.value:
                raise RuntimeError("Missing DIB buffer")
            old = g.SelectObject(dc, bitmap)
            if not old or old == c.c_void_p(-1).value:
                raise RuntimeError("Cannot select capture bitmap")
            stack.callback(g.SelectObject, dc, old)
            if not self._owned(hwnd) or not self.user.PrintWindow(hwnd, dc, PRINT_FLAGS):
                raise RuntimeError("PrintWindow failed")
            if not g.GdiFlush() or not self.is_war3_in_background():
                raise RuntimeError("Background capture interrupted")
            pixels = c.string_at(bits, width * height * 4)
        return _png(width, height, pixels)

    def close(self):
        proc = self.proc
        try:
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3)
                except (subprocess.TimeoutExpired, OSError):
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
        finally:
            self.stop.set()
            if self.thread and self.thread.ident is not None:
                self.thread.join()
            self.proc = self.hwnd = None
            if proc and hasattr(proc, "_handle"):
                proc._handle.Close()  # CPython Windows Popen owns a Handle, not a file object.

    def __exit__(self, *exc):
        self.close()
