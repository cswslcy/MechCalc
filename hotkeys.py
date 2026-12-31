# -*- coding: utf-8 -*-
"""Windows 全局热键管理：带修饰键、冲突检测、消息窗口独立线程。"""

import ctypes
import threading
import time

import win32api
import win32con
import win32gui

from engine import HOTKEY_LABELS, RESERVED_SHORTCUTS

MOD_MAP = {
    "ctrl": win32con.MOD_CONTROL,
    "alt": win32con.MOD_ALT,
    "shift": win32con.MOD_SHIFT,
    "win": win32con.MOD_WIN,
}

SPECIAL_KEYS = {
    "f1": win32con.VK_F1, "f2": win32con.VK_F2, "f3": win32con.VK_F3, "f4": win32con.VK_F4,
    "f5": win32con.VK_F5, "f6": win32con.VK_F6, "f7": win32con.VK_F7, "f8": win32con.VK_F8,
    "f9": win32con.VK_F9, "f10": win32con.VK_F10, "f11": win32con.VK_F11, "f12": win32con.VK_F12,
    "space": win32con.VK_SPACE, "tab": win32con.VK_TAB, "home": win32con.VK_HOME,
    "end": win32con.VK_END, "insert": win32con.VK_INSERT, "delete": win32con.VK_DELETE,
    "pgup": win32con.VK_PRIOR, "pgdn": win32con.VK_NEXT,
    "up": win32con.VK_UP, "down": win32con.VK_DOWN, "left": win32con.VK_LEFT, "right": win32con.VK_RIGHT,
    "num0": 0x60, "num1": 0x61, "num2": 0x62, "num3": 0x63, "num4": 0x64,
    "num5": 0x65, "num6": 0x66, "num7": 0x67, "num8": 0x68, "num9": 0x69,
}

MOD_NOREPEAT = 0x4000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_u32 = ctypes.windll.user32
_u32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
_u32.RegisterHotKey.restype = ctypes.c_bool
_u32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
_u32.UnregisterHotKey.restype = ctypes.c_bool
_u32.PeekMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
_u32.PeekMessageW.restype = ctypes.c_bool
_u32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
_u32.GetMessageW.restype = ctypes.c_ssize_t
_u32.DispatchMessageW.argtypes = [ctypes.c_void_p]
_u32.DispatchMessageW.restype = ctypes.c_ssize_t
_u32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
_u32.DefWindowProcW.restype = ctypes.c_ssize_t


def last_error():
    return ctypes.windll.kernel32.GetLastError()


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_void_p),
        ("lParam", ctypes.c_void_p),
        ("time", ctypes.c_uint),
        ("pt", ctypes.c_long * 2),
    ]


def parse_hotkey(text):
    """解析 'Ctrl+Alt+M' -> (mods, vk, 规范字符串)；返回 (None, None, 错误原因)。"""
    parts = [p.strip().lower() for p in str(text).split("+") if p.strip()]
    if not parts:
        return None, None, "请输入快捷键组合"
    mods = 0
    mod_names = []
    for p in parts[:-1]:
        if p in MOD_MAP:
            mods |= MOD_MAP[p]
            if p not in mod_names:
                mod_names.append(p)
        else:
            return None, None, f"不支持的修饰键「{p}」，仅可用 Ctrl / Alt / Shift / Win"
    if not mods:
        return None, None, "必须包含至少一个修饰键（Ctrl / Alt / Shift / Win），避免与正常输入冲突"
    key = parts[-1]
    if key in SPECIAL_KEYS:
        vk = SPECIAL_KEYS[key]
        key_disp = key.upper()
    elif len(key) == 1 and ("a" <= key <= "z" or "0" <= key <= "9"):
        vk = ord(key.upper())
        key_disp = key.upper()
    else:
        return None, None, f"不支持的主键「{key}」，可用 A~Z、0~9、F1~F12 等"
    order = ["ctrl", "alt", "shift", "win"]
    canonical = "+".join([m.capitalize() for m in order if m in mod_names] + [key_disp])
    return mods, vk, canonical


def _make_probe_window():
    def proc(hwnd, msg, wparam, lparam):
        if msg == win32con.WM_NCCREATE:
            return 1
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    wc = win32gui.WNDCLASS()
    wc.hInstance = win32api.GetModuleHandle(None)
    wc.lpszClassName = "MechCalcProbeClass"
    wc.lpfnWndProc = proc
    try:
        win32gui.RegisterClass(wc)
    except Exception:
        pass
    return win32gui.CreateWindow("MechCalcProbeClass", "probe", 0, 0, 0, 0, 0,
                                 win32con.HWND_MESSAGE, 0, wc.hInstance, None)


def check_hotkey_conflict(text, hotkeys, self_key=None):
    """返回 ''(无冲突) 或中文冲突原因；同时探测系统级占用。"""
    mods, vk, canonical = parse_hotkey(text)
    if vk is None:
        return canonical
    canon_key = canonical.lower()
    if canon_key in RESERVED_SHORTCUTS:
        return f"与内置快捷键冲突（{RESERVED_SHORTCUTS[canon_key]}），请另选组合"
    for action, combo in hotkeys.items():
        if action == self_key:
            continue
        _, _, other_canon = parse_hotkey(combo)
        if other_canon and other_canon.lower() == canon_key:
            return f"与「{HOTKEY_LABELS.get(action, action)}」的 {other_canon} 冲突"
    # 与本操作当前已生效的绑定相同：软件自身已持有该热键，视为可用
    own_combo = hotkeys.get(self_key)
    if own_combo:
        _, _, own_canon = parse_hotkey(own_combo)
        if own_canon and own_canon.lower() == canon_key:
            return ""
    hwnd = _make_probe_window()
    try:
        ctypes.windll.kernel32.SetLastError(0)
        ok = _u32.RegisterHotKey(hwnd, 9999, mods | MOD_NOREPEAT, vk)
        if not ok:
            err = last_error()
            if err == ERROR_HOTKEY_ALREADY_REGISTERED:
                return "该组合已被系统或其他软件占用，请另选组合"
            return f"系统无法注册该组合（错误码 {err}）"
        _u32.UnregisterHotKey(hwnd, 9999)
    finally:
        win32gui.DestroyWindow(hwnd)
    return ""


class GlobalHotkeyManager:
    def __init__(self, callback):
        self.callback = callback
        self.hotkeys = {}
        self._thread = None
        self._stop = threading.Event()
        self._hwnd = None
        self._lock = threading.Lock()
        self._class_seq = 0
        self.failed = {}

    def start(self, hotkeys):
        self.rebind(hotkeys)

    def rebind(self, hotkeys):
        with self._lock:
            self._stop.set()
            old = self._thread
            old_hwnd = self._hwnd
            self.hotkeys = dict(hotkeys)
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(self._stop, dict(hotkeys)), daemon=True)
            self._thread.start()
        if old_hwnd:
            try:
                win32gui.PostMessage(old_hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if old and old.is_alive():
            old.join(timeout=1.0)

    def stop(self):
        with self._lock:
            self._stop.set()
            t = self._thread
            hwnd = self._hwnd
        if hwnd:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
        if t and t.is_alive():
            t.join(timeout=1.0)

    def _run(self, stop_event, hotkeys):
        class_name = f"MechCalcHotkeyClass{self._class_seq}"
        self._class_seq += 1
        actions = {}

        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == win32con.WM_HOTKEY:
                action = actions.get(wparam)
                if action:
                    self.callback(action)
                return 0
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        wc = win32gui.WNDCLASS()
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = class_name
        wc.lpfnWndProc = wnd_proc
        try:
            win32gui.RegisterClass(wc)
        except Exception:
            pass
        hwnd = win32gui.CreateWindow(class_name, "MechCalcHotkey", 0, 0, 0, 0, 0,
                                     win32con.HWND_MESSAGE, 0, wc.hInstance, None)
        self._hwnd = hwnd
        failed = {}
        for idx, (action, combo) in enumerate(hotkeys.items(), start=1001):
            mods, vk, canon = parse_hotkey(combo)
            if vk is None:
                failed[action] = canon
                continue
            ctypes.windll.kernel32.SetLastError(0)
            ok = _u32.RegisterHotKey(hwnd, idx, mods | MOD_NOREPEAT, vk)
            if ok:
                actions[idx] = action
            else:
                err = last_error()
                failed[action] = "已被其他软件占用" if err == ERROR_HOTKEY_ALREADY_REGISTERED else f"注册失败（错误码 {err}）"
        self.failed = failed
        msg = _MSG()
        while not stop_event.is_set():
            if _u32.PeekMessageW(ctypes.byref(msg), hwnd, win32con.WM_HOTKEY, win32con.WM_HOTKEY, 1):
                _u32.DispatchMessageW(ctypes.byref(msg))
            else:
                time.sleep(0.01)
        for idx in actions:
            _u32.UnregisterHotKey(hwnd, idx)
        win32gui.DestroyWindow(hwnd)
        if self._hwnd == hwnd:
            self._hwnd = None
