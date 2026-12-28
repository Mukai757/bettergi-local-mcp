"""只读 Win32 窗口诊断。不激活窗口，不截屏，也不调用输入接口。"""
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(os.environ.get("BETTERGI_ROOT", r"C:\Program Files\BetterGI"))


def physical_point(x, y, rect, virtual):
    """1080p 设计坐标到物理像素和虚拟桌面坐标。rect 已含 DPI，不能重复缩放。"""
    l, t, width, height = rect
    vl, vt, vw, vh = virtual
    if not (0 <= x < 1920 and 0 <= y < 1080 and min(width, height, vw, vh) > 1):
        raise ValueError("outside_client")
    px, py = l + int(x * width / 1920), t + int(y * height / 1080)
    if not (vl <= px < vl+vw and vt <= py < vt+vh):
        raise ValueError("outside_desktop")
    return [px, py], [round(65535*(px-vl)/(vw-1)), round(65535*(py-vt)/(vh-1))]


class Entry(c.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                ("heap", c.c_size_t), ("mod", w.DWORD), ("threads", w.DWORD),
                ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                ("name", w.WCHAR*260)]


class Last(c.Structure):
    _fields_ = [("size", w.UINT), ("tick", w.DWORD)]


def processes():
    k = c.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = w.HANDLE
    handle = k.CreateToolhelp32Snapshot(2, 0)
    if handle == c.c_void_p(-1).value:
        raise OSError("process_list_unavailable")
    names = {"yuanshen.exe": "game", "genshinimpact.exe": "game",
             "bettergi.exe": "bgi", "skydive.exe": "skydive"}
    hits = {n: [] for n in names.values()}
    try:
        e = Entry()
        e.size = c.sizeof(e)
        ok = k.Process32FirstW(w.HANDLE(handle), c.byref(e))
        if not ok:
            raise OSError("process_list_unavailable")
        while ok:
            kind = names.get(e.name.lower())
            if kind:
                hits[kind].append(e.pid)
            ok = k.Process32NextW(w.HANDLE(handle), c.byref(e))
    finally:
        k.CloseHandle(w.HANDLE(handle))
    return hits


def last_input():
    li = Last(c.sizeof(Last), 0)
    if not c.windll.user32.GetLastInputInfo(c.byref(li)):
        raise OSError("input_clock_unavailable")
    return li.tick


def windows():
    u = c.windll.user32
    u.GetForegroundWindow.restype = w.HWND
    u.SetThreadDpiAwarenessContext.restype = c.c_void_p
    if not u.SetThreadDpiAwarenessContext(c.c_void_p(-4)):
        raise OSError("physical_coordinates_unavailable")
    return u


def probe():
    u = windows()
    pids = processes()
    matches = []
    virtual = [u.GetSystemMetrics(n) for n in (76, 77, 78, 79)]

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def collect(h, _):
        pid = w.DWORD()
        u.GetWindowThreadProcessId(w.HWND(h), c.byref(pid))
        if pid.value in pids["game"] and u.IsWindowVisible(w.HWND(h)):
            matches.append(h)
        return True

    if not u.EnumWindows(collect, 0):
        raise OSError("enum_windows")
    game = None
    if len(matches) == len(pids["game"]) == 1:
        hwnd = w.HWND(matches[0])
        rect, pt = w.RECT(), w.POINT()
        if not (u.GetClientRect(hwnd, c.byref(rect)) and u.ClientToScreen(hwnd, c.byref(pt))):
            raise OSError("client_rect")
        width, height = rect.right, rect.bottom
        x, y, vw, vh = virtual
        game = dict(hwnd=hwnd.value, clientWidth=width, clientHeight=height, left=pt.x, top=pt.y,
                    dpi=u.GetDpiForWindow(hwnd), foreground=hwnd.value == u.GetForegroundWindow(),
                    minimized=bool(u.IsIconic(hwnd)), is169=width*9 == height*16,
                    atLeast1080p=width >= 1920 and height >= 1080,
                    insideDesktop=x <= pt.x <= x+vw-width and y <= pt.y <= y+vh-height,
                    responsive=not bool(u.IsHungAppWindow(hwnd)))
    return dict(pids=pids, bgiRunning=bool(pids["bgi"]), gameWindow=game,
                inputAgeMs=(c.windll.kernel32.GetTickCount()-last_input()) % (2**32),
                monitors=u.GetSystemMetrics(80), virtualDesktop=virtual, timeMs=time.time_ns()//1000000,
                capture="not_requested", owner="unknown", queueDepth=0, installedRoot=str(ROOT),
                doctorFiles=(ROOT/"BetterGI.exe").is_file(), frameAgeMs=None,
                bridgeInstalled=(ROOT/"User/JsScript/GuardedPulse/manifest.json").is_file())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(probe(), ensure_ascii=False))
