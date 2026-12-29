#!/usr/bin/python3 -I
"""A16 Keylight: dim the first keyboard backlight step on the Zenbook A16 UX3607OA.

  python3 -I keylight.py check              inspect compatibility without writing
  sudo python3 -I keylight.py install 20    install service and select step 1
  sudo a16-keylight 5                       change brightness and select step 1
  sudo a16-keylight uninstall               remove service and restore stock step

Values are raw controller units from 1 to 85, not percentages.
"""
import ctypes
import fcntl
import glob
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import time

ADDR = 0x5B                    # secondary ASUS controller address
REQ, RESP = 0x10, 0x11
PAGE = 0xC4                    # mailbox
R_CMD, R_SUB, R_DATA = 0x30, 0x31, 0x32
CMD_KBD, SUB_EN, SUB_LVL, DATA_EN = 0x01, 0x81, 0x87, 0x04
MAX = 0x55
I2C_RDWR, I2C_M_RD = 0x0707, 0x0001


class Msg(ctypes.Structure):
    _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                ("len", ctypes.c_uint16), ("buf", ctypes.POINTER(ctypes.c_uint8))]


class Rdwr(ctypes.Structure):
    _fields_ = [("msgs", ctypes.POINTER(Msg)), ("nmsgs", ctypes.c_uint32)]


class Bus:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)

    def xfer(self, parts):
        """Group each transfer into one ioctl. A whole command takes several transfers."""
        bufs, msgs = [], (Msg * len(parts))()
        for i, p in enumerate(parts):
            read = isinstance(p, int)
            b = (ctypes.c_uint8 * p)() if read else (ctypes.c_uint8 * len(p))(*p)
            bufs.append(b)
            msgs[i] = Msg(ADDR, I2C_M_RD if read else 0, len(b),
                          ctypes.cast(b, ctypes.POINTER(ctypes.c_uint8)))
        count = fcntl.ioctl(self.fd, I2C_RDWR, Rdwr(msgs, len(parts)))
        if count != len(parts):
            raise OSError("incomplete I2C transfer")
        return bytes(bufs[-1])


def readb(bus, reg):
    return bus.xfer([[REQ, PAGE, reg], [RESP], 1])[0]


def writeb(bus, reg, val):
    bus.xfer([[REQ, PAGE, reg], [RESP, val]])


def wait_free(bus):
    for _ in range(5):
        if readb(bus, R_CMD) == 0:
            return
        time.sleep(0.006)
    raise RuntimeError("controller busy, stopped writing")


def command(bus, sub, data):
    if (sub, data) != (SUB_EN, DATA_EN) and not (sub == SUB_LVL and 1 <= data <= MAX):
        raise ValueError("unsupported keyboard command")
    wait_free(bus)
    writeb(bus, R_SUB, sub)
    writeb(bus, R_DATA, data)
    writeb(bus, R_CMD, CMD_KBD)
    wait_free(bus)


def set_level(bus, level):
    if type(level) is not int or not 1 <= level <= MAX:
        raise ValueError("brightness must be an integer from 1 to 85")
    command(bus, SUB_EN, DATA_EN)
    command(bus, SUB_LVL, level)


def slurp(path):
    try:
        with open(path, "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""



def find_bus():
    """Only inspect identification files. Never probe arbitrary bus addresses."""
    model = slurp("/proc/device-tree/model")
    dmi = slurp("/sys/class/dmi/id/product_name")
    if model != "ASUS Zenbook A16 (UX3607OA)" and dmi != "Zenbook A16 UX3607OA":
        sys.exit("Unsupported laptop. Expected ASUS Zenbook A16 UX3607OA.")
    matches = [d for d in glob.glob("/sys/bus/i2c/devices/*-0076")
               if "asus,zenbook-a16-ux3607oa-ec" in slurp(d + "/of_node/compatible").split()]
    if len(matches) != 1:
        sys.exit("Expected exactly one UX3607OA embedded controller.")
    driver = matches[0] + "/driver"
    if not os.path.exists(driver) or os.path.basename(os.path.realpath(driver)) != "asus-glymur-ec":
        sys.exit("The asus-glymur-ec driver is required.")
    number = os.path.basename(matches[0]).split("-")[0]
    if not re.fullmatch("[0-9]+", number):
        sys.exit("Invalid bus number.")
    if not os.path.isfile(LED) or slurp(os.path.join(os.path.dirname(LED), "max_brightness")) != "3":
        sys.exit("Expected a keyboard LED with steps 0 through 3.")
    return "/dev/i2c-" + number


LED = "/sys/class/leds/asus::kbd_backlight/brightness"
CONF = "/etc/a16-keylight.conf"
PROG = "/usr/local/bin/a16-keylight"
UNIT = "/etc/systemd/system/a16-keylight.service"
WAKE = "/etc/systemd/system/a16-keylight-wake.service"
SLEEPS = "suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target"

UNIT_TEXT = f"""[Unit]
Description=A16 Keylight keyboard dimmer
StartLimitIntervalSec=300
StartLimitBurst=20

[Service]
ExecStartPre=-/usr/bin/modprobe i2c-dev
ExecStart=/usr/bin/python3 -I {PROG} run
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
"""
WAKE_TEXT = f"""[Unit]
Description=Restore A16 Keylight after sleep
After={SLEEPS}

[Service]
Type=oneshot
ExecStart=/usr/bin/systemctl --no-block restart a16-keylight.service

[Install]
WantedBy={SLEEPS}
"""


def parse(text):
    text = text.strip()
    if len(text) > 2 or not text.isascii() or not text.isdigit() or not 1 <= int(text) <= MAX:
        sys.exit("Expected a value from 1 to 85.")
    return int(text)


def led_level():
    with open(LED) as f:
        return int(f.read())


class Watch:
    """Watch for writes to the keyboard brightness attribute."""
    def __init__(self, path):
        libc = ctypes.CDLL(None, use_errno=True)
        self.fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0 or libc.inotify_add_watch(self.fd, path.encode(), 0x2) < 0:
            raise OSError(ctypes.get_errno(), "inotify")

    def wait(self, seconds):
        if not select.select([self.fd], [], [], seconds)[0]:
            return False
        try:
            while os.read(self.fd, 4096):
                pass
        except BlockingIOError:
            pass
        return True


def apply(bus, value):
    """Replace only stock step 1."""
    for _ in range(3):
        if led_level() != 1:
            return False
        try:
            set_level(bus, value)
            return True
        except (OSError, RuntimeError) as e:
            print("Retrying:", e, flush=True)
            time.sleep(0.3)
    raise RuntimeError("keyboard command failed three times")


def settle(bus, watch, value):
    """Wait for the stock driver to settle, then reapply after a short delay."""
    for pause in (0.2, 0.8):
        while watch.wait(pause):
            pass
        apply(bus, value)
    return led_level()


def run():
    with open(CONF) as f:
        value = parse(f.read())
    for _ in range(60):
        if os.path.exists(LED):
            break
        time.sleep(1)
    path = find_bus()
    if not os.path.exists(path):
        sys.exit("Missing I2C device. Check the i2c-dev module.")
    bus = Bus(path)
    inode = os.stat(LED).st_ino
    watch = Watch(LED)
    if led_level() == 1:           # resync stock step after resume
        with open(LED, "w") as f:
            f.write("1")
    last = settle(bus, watch, value)
    print("Watching keyboard, value:", value, flush=True)
    while True:
        changed = watch.wait(5)
        if os.stat(LED).st_ino != inode:
            sys.exit("Keyboard reconnected, restarting.")
        if changed or led_level() != last:
            last = settle(bus, watch, value)


LEGACY = "/etc/systemd/system/billentyufeny.service"
SERVICES = ("a16-keylight.service", "a16-keylight-wake.service")


def write_file(path, content, mode=0o644):
    """Replace each installed file atomically, in its own directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        try:
            tmp.write(content)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            os.replace(tmp.name, target)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def ctl(*args):
    subprocess.run(["/usr/bin/systemctl", *args], check=True)


def check():
    bus = find_bus()
    print("ASUS Zenbook A16 UX3607OA, driver asus-glymur-ec")
    print("Keyboard step:", led_level())
    print("Controller bus:", bus, "(present)" if os.path.exists(bus) else "(i2c-dev not loaded)")
    if os.path.exists(LEGACY):
        print("Legacy billentyufeny service found. Do not run both versions.")
    print("Identification only. No controller commands sent.")


def change(value):
    write_file(CONF, f"{value}\n".encode())
    ctl("restart", SERVICES[0])
    Path(LED).write_text("1")
    time.sleep(4)
    ctl("is-active", "--quiet", SERVICES[0])
    print(f"Step 1 is configured for {value}/85.")


def install(value):
    if any(os.path.lexists(p) for p in (PROG, CONF, UNIT, WAKE)):
        sys.exit("A16 Keylight files already exist. Use the installed command or inspect them first.")
    path = find_bus()
    if not os.path.exists(path):
        subprocess.run(["/usr/bin/modprobe", "i2c-dev"], check=True)
        if not os.path.exists(find_bus()):
            sys.exit("Missing I2C device after loading i2c-dev.")
    write_file(PROG, Path(__file__).read_bytes(), 0o755)
    write_file(UNIT, UNIT_TEXT.encode())
    write_file(WAKE, WAKE_TEXT.encode())
    ctl("daemon-reload")
    ctl("enable", *SERVICES)
    change(value)


def uninstall():
    # Allow removal even when a kernel update has changed device detection.
    if slurp(UNIT) != UNIT_TEXT.strip() or slurp(WAKE) != WAKE_TEXT.strip():
        sys.exit("Missing or modified service definitions. Inspect them before removal.")
    ctl("disable", "--now", *SERVICES)
    for path in (WAKE, UNIT, CONF, PROG):
        Path(path).unlink(missing_ok=True)
    ctl("daemon-reload")
    if os.path.exists(LED) and led_level() == 1:
        try:
            find_bus()
        except SystemExit:
            print("Device no longer matches. Skipping the stock step reset.")
        else:
            Path(LED).write_text("1")
    print("A16 Keylight removed.")


def main(args):
    if not args or args in (["-h"], ["--help"]):
        print(__doc__)
        return
    if args == ["check"]:
        check()
        return
    if len(args) == 1 and args[0] not in ("run", "uninstall"):
        args = ["set", args[0]]
    if args in (["run"], ["uninstall"]):
        value = None
    elif len(args) == 2 and args[0] in ("install", "set"):
        value = parse(args[1])
    else:
        sys.exit(__doc__)
    if os.geteuid() != 0:
        sys.exit("This operation needs root privileges.")
    if args == ["uninstall"]:
        uninstall()
        return
    if os.path.exists(LEGACY):
        sys.exit("Legacy billentyufeny service detected. Refusing to run both controllers.")
    if args == ["run"]:
        run()
    elif args[0] == "install":
        install(value)
    else:
        find_bus()
        if not all(os.path.isfile(p) for p in (PROG, UNIT, WAKE)):
            sys.exit("Install A16 Keylight first.")
        change(value)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"A16 Keylight failed: {error}")
