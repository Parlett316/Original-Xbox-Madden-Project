"""Drive PCSX2 for unattended PS2 tests: boot a disc, press pad buttons, take screenshots.

    python pcsx2.py setup                 # make the private data folder (keyboard pad, BIOS path)
    python pcsx2.py boot <disc.iso>       # start PCSX2 on it (returns at once)
    python pcsx2.py press <keys...>       # e.g. press start 2 cross down cross   (numbers = seconds to wait)
    python pcsx2.py shot <out.png>        # screenshot of the game (PCSX2's own, F8)
    python pcsx2.py log [N]               # last N lines of the emulator log
    python pcsx2.py stop

Runs PCSX2 with its own data folder (-datapath, default <scratch>/pcsx2data or $PCSX2_DATA),
so the user's settings, memory cards and save states are never touched. `setup` copies the
user's PCSX2.ini there, points the BIOS folder at an absolute path and maps pad 1 to the
keyboard (below). Keys go to PCSX2's window with SendInput, so it is brought to the front.
"""
import ctypes
import ctypes.wintypes as wt
import glob
import os
import re
import shutil
import subprocess
import sys
import time

EXE = r'C:\Program Files\PCSX2\pcsx2-qt.exe'
USER_INI = os.path.expanduser(r'~\OneDrive\Documents\PCSX2\inis\PCSX2.ini')
DATA = os.environ.get('PCSX2_DATA') or os.path.join(os.environ.get('TEMP', '.'), 'pcsx2data')
BIOS_DIR = r'C:\RetroBat\bios'
ROOT = os.path.join(DATA, 'PCSX2')   # -datapath is a home folder: PCSX2 keeps its files in PCSX2 under it

# pad button -> (PCSX2 binding, Windows virtual key)
PAD = {
    'up': ('Keyboard/Up', 0x26), 'down': ('Keyboard/Down', 0x28),
    'left': ('Keyboard/Left', 0x25), 'right': ('Keyboard/Right', 0x27),
    'cross': ('Keyboard/X', 0x58), 'circle': ('Keyboard/C', 0x43),
    'square': ('Keyboard/Z', 0x5A), 'triangle': ('Keyboard/S', 0x53),
    'start': ('Keyboard/Return', 0x0D), 'select': ('Keyboard/Backspace', 0x08),
    'l1': ('Keyboard/Q', 0x51), 'r1': ('Keyboard/W', 0x57),
    'l2': ('Keyboard/1', 0x31), 'r2': ('Keyboard/2', 0x32),
}
PAD_NAMES = {'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'cross': 'Cross',
             'circle': 'Circle', 'square': 'Square', 'triangle': 'Triangle', 'start': 'Start',
             'select': 'Select', 'l1': 'L1', 'r1': 'R1', 'l2': 'L2', 'r2': 'R2'}
VK_F8 = 0x77

user32 = ctypes.WinDLL('user32', use_last_error=True)


def setup():
    os.makedirs(os.path.join(ROOT, 'inis'), exist_ok=True)
    s = open(USER_INI, encoding='utf-8-sig').read()
    s = re.sub(r'(?m)^Bios = .*$', 'Bios = ' + BIOS_DIR.replace('\\', '\\\\'), s)
    for key, val in (('ConfirmShutdown', 'false'), ('SaveStateOnShutdown', 'false'),
                     ('PauseOnFocusLoss', 'false'), ('StartFullscreen', 'false')):
        s = re.sub(rf'(?m)^{key} = .*$', f'{key} = {val}', s)
    pad = '[Pad1]\nType = DualShock2\n' + ''.join(f'{PAD_NAMES[k]} = {b}\n' for k, (b, _) in PAD.items()) + '\n'
    s = re.sub(r'\[Pad1\]\n.*?\n\n', lambda m: pad, s, flags=re.S)
    open(os.path.join(ROOT, 'inis', 'PCSX2.ini'), 'w', encoding='utf-8').write(s)
    print('data folder', ROOT)


def boot(iso):
    if not os.path.exists(os.path.join(ROOT, 'inis', 'PCSX2.ini')):
        setup()
    log = os.path.join(ROOT, 'logs', 'emulog.txt')
    if os.path.exists(log):
        os.remove(log)
    subprocess.Popen([EXE, '-datapath', DATA, '-batch', '-fastboot', '-nofullscreen', '--', os.path.abspath(iso)],
                     creationflags=subprocess.DETACHED_PROCESS)
    print('booting', iso)


def window():
    """The PCSX2 window showing the game (title is not the bare 'PCSX2 ...' main window)."""
    found = []
    pids = set()
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq pcsx2-qt.exe', '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.strip('"').split('","')
        if len(parts) > 1 and parts[1].isdigit():
            pids.add(int(parts[1]))

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(hwnd, _):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(each, 0)
    if not found:
        raise SystemExit('PCSX2 is not running')
    return found[0][0]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wt.WORD), ('wScan', wt.WORD), ('dwFlags', wt.DWORD), ('time', wt.DWORD),
                ('dwExtraInfo', ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [('ki', KEYBDINPUT), ('pad', ctypes.c_byte * 32)]
    _anonymous_ = ('u',)
    _fields_ = [('type', wt.DWORD), ('u', _U)]


EXTENDED = {0x25, 0x26, 0x27, 0x28}


def key(vk, up):
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = 0x0008 | (0x0002 if up else 0) | (0x0001 if vk in EXTENDED else 0)   # scancode input
    i = INPUT(type=1, ki=KEYBDINPUT(0, scan, flags, 0, 0))
    user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))


def focus():
    hwnd = window()
    user32.ShowWindow(hwnd, 9)
    # Windows only lets the foreground app hand over focus: a tap of Alt makes that allowed
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.3)


def press(*seq):
    focus()
    for item in seq:
        if re.fullmatch(r'[\d.]+', item):
            time.sleep(float(item))
            continue
        name, _, hold = item.partition(':')
        vk = PAD[name.lower()][1] if name.lower() in PAD else int(name, 0)
        key(vk, False)
        time.sleep(float(hold) if hold else 0.12)
        key(vk, True)
        time.sleep(0.35)


def shot(out):
    snaps = os.path.join(ROOT, 'snaps')
    before = set(glob.glob(os.path.join(snaps, '*.png')))
    press(hex(VK_F8))
    for _ in range(30):
        time.sleep(0.2)
        new = set(glob.glob(os.path.join(snaps, '*.png'))) - before
        if new:
            src = new.pop()
            for _ in range(50):           # PCSX2 writes it from another thread
                try:
                    shutil.copyfile(src, out)
                    os.remove(src)
                    print(out)
                    return
                except PermissionError:
                    time.sleep(0.2)
    raise SystemExit('no screenshot appeared')


def log(n=30):
    p = os.path.join(ROOT, 'logs', 'emulog.txt')
    lines = open(p, encoding='utf-8', errors='replace').read().splitlines()
    print('\n'.join(lines[-int(n):]))


def stop():
    subprocess.run(['taskkill', '/IM', 'pcsx2-qt.exe', '/F'], capture_output=True)


if __name__ == '__main__':
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ('', [])
    fn = {'setup': setup, 'boot': boot, 'press': press, 'shot': shot, 'log': log, 'stop': stop}.get(cmd)
    if not fn:
        raise SystemExit(__doc__)
    fn(*args)
