"""Morning Bible for Windows.

After 5+ hours of no keyboard/mouse use (counted from 7pm), your first activity opens
the Bible website and minimizes every other window for LOCK_MINUTES (minimum 10).
No extra packages needed. Test mode: run  pythonw morning_bible.pyw --test
"""
import ctypes, json, os, sys, time, webbrowser
from ctypes import wintypes
from datetime import datetime, timedelta

# ---- settings you can change ----
LOCK_MINUTES = 15                       # minimum 10
BIBLE_URL = "https://www.bible.com/"    # YouVersion on the web
NIGHT_START_HOUR = 19                   # inactivity counts from 7pm
NIGHT_END_HOUR = 6                      # a gap that began before 6am still counts
WAKE_GAP_MINUTES = 300                  # 5 hours of no use
# ---------------------------------

LOCK_MINUTES = max(10, LOCK_MINUTES)
user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
STATE = os.path.join(os.environ.get("APPDATA", "."), "morning_bible.json")
# windows that must stay usable (desktop, taskbar, lock screen)
SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW",
                 "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
                 "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "LogonUI Logon Window"}


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    li = LASTINPUTINFO(); li.cbSize = ctypes.sizeof(li)
    user32.GetLastInputInfo(ctypes.byref(li))
    return ((kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


def is_wake(last_ts, now_ts):
    last, now = datetime.fromtimestamp(last_ts), datetime.fromtimestamp(now_ts)
    seven = last.replace(hour=NIGHT_START_HOUR, minute=0, second=0, microsecond=0)
    if seven <= last:
        seven += timedelta(days=1)
    if seven < now:
        start = seven                                    # idle through 7pm: count from 7pm
    elif last.hour >= NIGHT_START_HOUR or last.hour < NIGHT_END_HOUR:
        start = last                                     # last used late at night
    else:
        return False                                     # daytime gaps never count
    return (now - start).total_seconds() >= WAKE_GAP_MINUTES * 60


def load():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:
        return {}


def save(d):
    try:
        with open(STATE, "w") as f:
            json.dump(d, f)
    except Exception:
        pass


def window_info(hwnd):
    cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(512)
    user32.GetClassNameW(hwnd, cls, 256)
    user32.GetWindowTextW(hwnd, title, 512)
    return cls.value, title.value


def enforce():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return
    cls, title = window_info(hwnd)
    t = title.lower()
    if cls in SHELL_CLASSES or "bible" in t or "youversion" in t:
        return
    user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE


def main():
    state = load()
    lock_until = 0.0
    now = time.time()
    last_input = state.get("last_input", now)
    if "--test" in sys.argv:
        lock_until = now + LOCK_MINUTES * 60
        webbrowser.open(BIBLE_URL)
    while True:
        now = time.time()
        cur = now - idle_seconds()                       # moment of the most recent input
        if cur - last_input > 60 and idle_seconds() < 15:   # you just came back after a gap
            if is_wake(last_input, now):
                lock_until = now + LOCK_MINUTES * 60
                webbrowser.open(BIBLE_URL)
        if cur > last_input:
            last_input = cur
            save({"last_input": last_input})
        if now < lock_until:
            enforce()
        time.sleep(1)


if __name__ == "__main__":
    main()