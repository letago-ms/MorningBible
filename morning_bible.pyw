"""Bible - Multi Version lock app for Windows.

From 9pm to 5am, opens the Bible - Multi Version app for 45-minute blocks with
15-minute breaks. After 5+ hours of no keyboard/mouse use (counted from 7pm),
your first activity opens the app and minimizes every other window for 90 minutes.
No extra packages needed. Test mode: run  pythonw morning_bible.pyw --test
"""
import ctypes, json, os, subprocess, sys, time
from ctypes import wintypes
from datetime import datetime, timedelta

# ---- settings you can change ----
WAKE_LOCK_MINUTES = 90                  # minimum 10
BIBLE_APP_NAME = "Bible - Multi Version"
NIGHT_START_HOUR = 19                   # inactivity counts from 7pm
NIGHT_END_HOUR = 6                      # a gap that began before 6am still counts
WAKE_GAP_MINUTES = 300                  # 5 hours of no use
SCHEDULE_START_HOUR = 21
SCHEDULE_END_HOUR = 5
SCHEDULE_LOCK_MINUTES = 45
SCHEDULE_BREAK_MINUTES = 15
# ---------------------------------

WAKE_LOCK_MINUTES = max(10, WAKE_LOCK_MINUTES)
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


def scheduled_block(now_ts):
    now = datetime.fromtimestamp(now_ts)
    minute_of_day = now.hour * 60 + now.minute
    start_minute = SCHEDULE_START_HOUR * 60
    end_minute = SCHEDULE_END_HOUR * 60

    if minute_of_day >= start_minute:
        schedule_start = now.replace(hour=SCHEDULE_START_HOUR, minute=0,
                                     second=0, microsecond=0)
    elif minute_of_day < end_minute:
        schedule_start = (now - timedelta(days=1)).replace(
            hour=SCHEDULE_START_HOUR, minute=0, second=0, microsecond=0
        )
    else:
        return None, False

    elapsed_minutes = int((now - schedule_start).total_seconds() // 60)
    block_number = elapsed_minutes // (SCHEDULE_LOCK_MINUTES + SCHEDULE_BREAK_MINUTES)
    block_start = schedule_start + timedelta(
        minutes=block_number * (SCHEDULE_LOCK_MINUTES + SCHEDULE_BREAK_MINUTES)
    )
    is_locked = elapsed_minutes % (SCHEDULE_LOCK_MINUTES + SCHEDULE_BREAK_MINUTES) < SCHEDULE_LOCK_MINUTES
    return block_start, is_locked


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


def launch_bible_app():
    command = (
        "$app = Get-StartApps | Where-Object { $_.Name -ieq 'Bible - Multi Version' } "
        "| Select-Object -First 1; if ($app) { $app.AppID }"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.SubprocessError) as exc:
        user32.MessageBoxW(None, "Could not find the Windows app launcher:\n{}".format(exc),
                           BIBLE_APP_NAME, 0x10)
        return False

    app_id = result.stdout.strip()
    if not app_id:
        user32.MessageBoxW(
            None, '"{}" is not installed or is not listed in the Start menu.'.format(BIBLE_APP_NAME),
            BIBLE_APP_NAME, 0x10
        )
        return False

    try:
        os.startfile("shell:AppsFolder\\" + app_id)
    except OSError as exc:
        user32.MessageBoxW(None, "Could not launch {}:\n{}".format(BIBLE_APP_NAME, exc),
                           BIBLE_APP_NAME, 0x10)
        return False
    return True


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
    if cls in SHELL_CLASSES or title.casefold() == BIBLE_APP_NAME.casefold():
        return
    user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE


def main():
    state = load()
    lock_until = 0.0
    last_scheduled_block = None
    now = time.time()
    last_input = state.get("last_input", now)
    if "--test" in sys.argv:
        if not launch_bible_app():
            return
        lock_until = now + WAKE_LOCK_MINUTES * 60
    while True:
        now = time.time()
        cur = now - idle_seconds()                       # moment of the most recent input
        launched_this_loop = False
        if cur - last_input > 60 and idle_seconds() < 15:   # you just came back after a gap
            if is_wake(last_input, now):
                if launch_bible_app():
                    lock_until = now + WAKE_LOCK_MINUTES * 60
                launched_this_loop = True
        block_start, scheduled_lock = scheduled_block(now)
        if scheduled_lock and block_start != last_scheduled_block:
            if not launched_this_loop:
                launch_bible_app()
            last_scheduled_block = block_start
        if cur > last_input:
            last_input = cur
            save({"last_input": last_input})
        if scheduled_lock or (block_start is None and now < lock_until):
            enforce()
        time.sleep(1)


if __name__ == "__main__":
    main()