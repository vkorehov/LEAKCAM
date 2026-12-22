"""Shared helpers for unattended LEAKCAM test runners (2026-10-24: runners must not live in a scratch folder).

  bl(command, secs=1.5, until=None)   one BL616 shell command on BL_PORT (opened per call), its output
  k230()                              the K230 console K230_PORT (raw), waits up to 60 s for the port
  cmd(fd, command, secs, until=None)  send a line (or None: only read) and read until `until` (regex) or `secs`;
                                      drains what is already waiting first, so a leftover prompt cannot end the
                                      read early (tests/test100 Obstacles)
  wifi_credentials()                  (ssid, psk) from ~/.leakcam_wifi, never from the repo
  log(*parts)                         time-stamped line to stdout

Without a cable (the default bench since 2026-12-21: a charger on the relay box, the board on Wi-Fi) the same calls go
through the bench server's console orders (server/console.go, firmware/bl616_full/rcon.h): wifi() says which way this
process talks, decided once at its first use (LEAKCAM_LINK=usb|wifi forces it). Only the full firmware takes orders:
the setup firmware, a sleeping board, ISP and flashing need the cable.

The K230 console interleaves kernel log lines with shell output character by character: judge results by counters
or exact checksums, not by long text matches (tests/test100).
"""
import atexit
import os
import re
import json
import math
import select
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

# the BL616's two CDC ports by USB interface, not ttyACM0/1: a phone on adb adds its own ACM port, and a port held
# open across a BL616 reset shifts the numbers (tests/test040, 2026-10-28: the board came back as ttyACM1/ttyACM3).
# udev links (99-leakcam.rules): the serial number is the board's device ID since use case 2 (tests/test111)
BL_PORT = "/dev/leakcam-bl616"
K230_PORT = "/dev/leakcam-k230"


def log(*parts):
    print(time.strftime("%H:%M:%S ") + " ".join(str(p) for p in parts), flush=True)


# the server the tests talk to (tools/test-runner/phone.py SERVER): the bench server on the LAN, or from anywhere its
# public name, LEAKCAM_SERVER=https://<name>:8443 (user 2026-12-21: "even if you leave wifi, you can run tests?",
# "implement simple APIs for public endpoint to allow tests"). There the server lets in only listed client keys
# (server/auth.go): this host's own, CLIENT_DIR's key.pem + cert.pem (600, made once by openssl, never printed; its
# code is in the server's LEAKCAM_ALLOWED file). One opener for the whole process: every urlopen() of every tool
# carries the key.
SERVER = os.environ.get("LEAKCAM_SERVER", "http://192.168.1.131:8090").rstrip("/")
CLIENT_DIR = os.path.expanduser("~/.leakcam_client")
_handlers = []
if SERVER.startswith("https://"):
    import ssl
    _ctx = ssl.create_default_context()
    _ctx.load_cert_chain(os.path.join(CLIENT_DIR, "cert.pem"), os.path.join(CLIENT_DIR, "key.pem"))
    _handlers.append(urllib.request.HTTPSHandler(context=_ctx))


class _Retrying(urllib.request.OpenerDirector):
    """every urlopen() of the process asked up to 3 times when nothing answers (an HTTP error is an answer): through
    the public name a quarter of the requests got no answer in 5 s while the rest took 0.2 s (2026-12-22 11:15, the
    Mac on its work VPN) and every test166 run failed on one of them. A repeated request is harmless for these tools
    (a console order's token echoed twice: the last counts; a check answer set twice: the same)"""

    def open(self, fullurl, data=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT):
        for i in range(3):
            try:
                return super().open(fullurl, data, timeout)
            except urllib.error.HTTPError:
                raise
            except OSError:
                if i == 2:
                    raise


_opener = urllib.request.build_opener(*_handlers)
_opener.__class__ = _Retrying
urllib.request.install_opener(_opener)
BENCH_BOARD = os.environ.get("LEAKCAM_BOARD", "7C3E8262B149")   # the bench board, when no cable names it
NET_SLACK = 8                            # s over a command's own time: the order's check-in and the text's way back
# s an order may wait at the server for its turn: the server gives one order per check-in answer and keeps at most 8
# (server/console.go ConsoleWaiting); with orders ahead of it, its "console <n>:" line comes that much later. An order
# read only for secs + NET_SLACK was given up and asked again behind itself, the queue filled and every further order
# got 429 (test166 2026-12-21: firmware() said None twice with the board online on the full firmware)
ORDER_WAIT = 60
_link = []                               # ["usb" | "wifi"], decided at the first use
_nets = {}                               # fd -> _Net: the consoles this process has open through the server
_bl_net = []


def _http(method, path, body=None, secs=5):
    """one request to the bench server: (status, text, headers); (0, "", {}) when it does not answer"""
    req = urllib.request.Request(SERVER + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method)
    try:                                         # urlopen() retries a request nothing answered (_Retrying)
        with urllib.request.urlopen(req, timeout=secs) as r:
            return r.status, r.read().decode(errors="replace"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), e.headers
    except OSError:
        return 0, "", {}


def wifi():
    """True: this process reaches the board through the server (no BL616 port at its first use and the server has
    the bench board present), False: over the cable"""
    if not _link:
        want = os.environ.get("LEAKCAM_LINK")
        if not want:
            st, text, _ = (0, "", None) if os.path.exists(BL_PORT) else _http("GET", f"/v1/devices/{BENCH_BOARD}")
            want = "wifi" if st == 200 and json.loads(text).get("online") else "usb"
        _link.append(want)
        if want == "wifi":
            log(f"no cable: the board's consoles through "
                f"{'the public name' if SERVER.startswith('https://') else SERVER} (board {BENCH_BOARD})")
    return _link[0] == "wifi"


class _Net:
    """one console through the server as a file descriptor a test reads like a port: the BL616's own ("blog": its
    lines only while a console order's window is open) or the K230's ("klog": always, a few seconds late). A thread
    copies the server's log from where it ended at the open into the descriptor; lines a test writes to the
    descriptor itself go out as orders with 5 s windows (cmd() gives its own time)."""

    def __init__(self, which):
        self.which = which
        mine, theirs = socket.socketpair()
        mine.setblocking(False)
        theirs.setblocking(False)
        # Linux: a plain descriptor (tests os.read / os.close it like a port). Windows (the scheduled runs on the PC,
        # user 2026-12-22: "coordinate it from windows pc"): a socket is not a file there, so the socket object stays
        # and ready() / rd() / close() use it; its handle number is the key
        self.mine = mine
        if os.name == "nt":
            self.sock, self.fd, self.ino = theirs, theirs.fileno(), None
        else:
            self.sock, self.fd = None, theirs.detach()
            self.ino = os.fstat(self.fd).st_ino
        self.at = int(_http("GET", f"/v1/devices/{BENCH_BOARD}/{which}?from=999999999999")[2].get("X-End", 0))
        _nets[self.fd] = self
        threading.Thread(target=self._copy, daemon=True).start()

    def order(self, line, secs):
        """a line (None: only listen) to this console, the BL616 keeping its own text for secs: the order's number,
        0 when the server did not take it"""
        body = {"ms": max(100, min(300000, math.ceil(secs * 1000)))}
        if line is not None:
            body["k230" if self.which == "klog" else "cmd"] = line
        t0 = time.time()
        st, text, _ = _http("POST", f"/v1/devices/{BENCH_BOARD}/console", body)
        while st == 429 and time.time() - t0 < ORDER_WAIT:   # the queue full: wait for room, not fail (ORDER_WAIT)
            time.sleep(1)
            st, text, _ = _http("POST", f"/v1/devices/{BENCH_BOARD}/console", body)
        if st != 200:
            log(f"console order not taken ({st} {text.strip()[:80]})")
            return 0
        return json.loads(text)["n"]

    def _copy(self):
        typed = b""
        while True:
            try:
                typed += self.mine.recv(4096)
                if not typed:
                    break                        # the test closed its end
            except BlockingIOError:
                pass
            except OSError:
                break
            while b"\n" in typed:
                line, typed = typed.split(b"\n", 1)
                if line.strip():
                    self.order(line.decode(errors="replace").strip(), 5)
            st, text, h = _http("GET", f"/v1/devices/{BENCH_BOARD}/{self.which}?from={self.at}")
            if st == 200 and text:
                self.at = int(h.get("X-End", self.at + len(text.encode())))
                try:
                    self.mine.sendall(text.encode())
                except OSError:
                    break
            time.sleep(0.25)
        self.mine.close()


def _net(fd):
    """the server console behind a descriptor, None for a real port (or a number used again after a close)"""
    n = _nets.get(fd)
    if n is None or n.sock is not None:
        return n
    try:
        return n if os.fstat(fd).st_ino == n.ino else None
    except OSError:
        return None


def ready(fd, secs):
    """something to read on a port or a server console within secs"""
    n = _net(fd)
    return bool(select.select([n.sock if n and n.sock else fd], [], [], secs)[0])


def rd(fd, size=65536):
    """what is waiting on a port or a server console (b"" when nothing)"""
    n = _net(fd)
    if n and n.sock:
        try:
            return n.sock.recv(size)
        except BlockingIOError:
            return b""
    return os.read(fd, size)


def close(fd):
    """a port or a server console closed"""
    n = _nets.pop(fd, None)
    if n and n.sock:
        n.sock.close()
    else:
        os.close(fd)


def _read(fd, secs, until, end=None):
    out, t0 = b"", time.time()
    while time.time() - t0 < secs:
        if ready(fd, 0.05):
            try:
                out += rd(fd)
            except OSError:
                break
        if (until and re.search(until.encode(), out)) or (end and end in out):
            break
    return out


def _net_cmd(net, c, secs, until):
    """cmd() through the server. The BL616's console: the text between the order's own two lines, back as soon as
    its window ends ("console <n>: end") or `until` is there. The K230's: until `until`, else for secs. A read
    without a command: the BL616's needs a listening order (1 s or more), the K230's none."""
    if c is None and (net.which == "klog" or secs < 1):
        return _read(net.fd, secs + (NET_SLACK if until else 0), until).decode(errors="replace").replace("\r", "")
    _read(net.fd, 0.05, None)                    # what waited: a leftover prompt must not end the read
    n = net.order(c, secs)
    if not n:
        return ""
    if net.which == "klog":
        return _read(net.fd, secs + NET_SLACK, until).decode(errors="replace").replace("\r", "")
    # its turn first (ORDER_WAIT: orders ahead of it), then its window
    out = _read(net.fd, ORDER_WAIT, None, f"console {n}: ".encode())
    if f"console {n}: ".encode() in out and f"console {n}: end".encode() not in out:
        out += _read(net.fd, secs + NET_SLACK, until, f"console {n}: end".encode())
    out = out.decode(errors="replace").replace("\r", "")
    m = re.search(rf"console {n}: [^\n]*\n", out)   # not at a line's start when a prompt waited before it
    return out[m.end():].split(f"console {n}: end")[0] if m else ""


def openp(path):
    """a console port, raw (without a cable: the same console through the server, _Net); OSError also when its device is going (a firmware switch: the node is still there but
    tcgetattr fails with EIO, 2026-11-07 test117), so callers retry it like a missing port"""
    if path in (BL_PORT, K230_PORT) and wifi():
        return _Net("blog" if path == BL_PORT else "klog").fd
    import termios                      # a cable port: Linux only
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        a = termios.tcgetattr(fd)
        a[0] = a[1] = a[3] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        termios.tcsetattr(fd, termios.TCSANOW, a)
    except termios.error as e:
        os.close(fd)
        raise OSError(*e.args) from e
    return fd


def cmd(fd, c, secs, until=None):
    net = _net(fd)
    if net:
        return _net_cmd(net, c, secs, until)
    if c is not None:
        t1 = time.time()
        while time.time() - t1 < 0.3 and select.select([fd], [], [], 0.05)[0]:
            try:
                os.read(fd, 65536)
            except OSError:
                break
        data, t1 = c.encode() + b"\r\n", time.time()
        while data:                                  # non-blocking port: a full buffer says EAGAIN, wait for room
            try:
                data = data[os.write(fd, data):]
            except BlockingIOError:
                if time.time() - t1 > 5:
                    raise
                select.select([], [fd], [], 0.1)
    out = b""
    t0 = time.time()
    while time.time() - t0 < secs:
        if select.select([fd], [], [], 0.05)[0]:
            try:
                out += os.read(fd, 65536)
            except OSError:
                break
        if until and re.search(until.encode(), out):
            break
    return out.decode(errors="replace").replace("\r", "")


XHCI = "0000:0a:00.0"   # this VM's USB controller (VMware passthrough)


def xhci_reset():
    """the VM's USB controller stops (`hub_ext_port_status failed`, err -32), mostly when the BL616 re-enumerates at
    a firmware switch (2026-11-05/06, test113 3 times): unbind + bind brings every device back"""
    log("BL616 port missing: the VM's USB controller reset (xhci unbind/bind)")
    for op in ("unbind", "bind"):
        subprocess.run(["sudo", "-n", "tee", f"/sys/bus/pci/drivers/xhci_hcd/{op}"], input=XHCI, text=True,
                       capture_output=True)
        time.sleep(2)


_bl_seen = [0.0]                         # when this process last opened the BL616's port


def bl(c, secs=1.5, until=None, _retry=True):
    if wifi():
        if not _bl_net:
            _bl_net.append(_Net("blog"))         # one for the process: an open per command would miss late lines
        _bl_seen[0] = time.time()
        return _net_cmd(_bl_net[0], c, secs, until)
    for i in range(150):                # 30 s, polled every 0.2 s (no fixed waits, user 2026-11-09)
        try:
            fd = openp(BL_PORT)
            _bl_seen[0] = time.time()
            break
        except OSError:
            # the controller's fault, not a sleeping BL616 (which has no port either): its hub error in the log, or a
            # port this process had less than a minute ago (a reset, a wake from HBN) still gone after 10 s - the VM
            # missed the re-enumeration with no error logged (2026-11-10: test124's watchdog reset, test141's wake,
            # both back at once after the reset)
            if i == 50 and ("hub_ext_port_status failed" in subprocess.run(
                    ["sudo", "-n", "dmesg"], capture_output=True, text=True).stdout[-2000:]
                    or time.time() - _bl_seen[0] < 60 + 10):
                xhci_reset()
            time.sleep(0.2)
    else:
        log("BL616 port missing")
        return ""
    try:
        if i >= 50:
            cmd(fd, "", 1)      # the first command after a reconnect got lost once (the erase, 2026-11-06)
        r = cmd(fd, c, secs, until)
    except OSError:
        if not _retry:
            raise
        # the port went away under the command (a firmware switch right then: ENODEV, test111 2026-11-10): asked
        # again once it is back, as a missing port is waited for
        try:
            os.close(fd)
        except OSError:
            pass
        return bl(c, secs, until, False)
    os.close(fd)
    return r


def bl_back(secs=60):
    """after a BL616 reboot or switch: its port gone (up to 3 s), then back with a shell that answers; seconds, None if
    not in secs. In place of fixed sleeps after `reboot` (user 2026-11-09: "no need to wait")"""
    t0 = time.time()
    if wifi():
        # the board's next check-in at the server (asking before it would only queue orders), then its shell
        seen = lambda: json.loads(_http("GET", f"/v1/devices/{BENCH_BOARD}")[1] or "{}").get("last_seen_s", -1)  # noqa: E731
        while time.time() - t0 < secs:
            s = seen()
            if 0 <= s < time.time() - t0 - 1 and "leakcam-build" in bl("slot", 1, r"leakcam-build \S+"):
                return time.time() - t0
            time.sleep(0.3)
        return None
    while time.time() - t0 < 3 and os.path.exists(BL_PORT):
        time.sleep(0.05)
    while time.time() - t0 < secs:
        if os.path.exists(BL_PORT):
            try:
                if re.search(r"leakcam-build|/>", bl("slot", 1, r"leakcam-build \S+")):
                    return time.time() - t0
            except OSError:
                pass
        time.sleep(0.1)
    return None


def k230():
    for _ in range(60):
        try:
            return openp(K230_PORT)
        except OSError:
            time.sleep(1)
    return None


def store_open():
    """The BL616's easyflash (PIN, TLS credentials) open for the provision tools. The setup test bed (build
    "setup_test") has the product's `provision` command but opens easyflash only with `lp_boot`; after a flash or a
    reboot `provision pin` / `provision tls` failed there (2026-11-12, test040 --flash: provision_pin took the bed for
    the product, provision_tls said "built before mTLS?"). The product firmwares open it at boot: nothing to do."""
    if re.search(r"leakcam-build setup_test", bl("slot", 2, r"leakcam-build \S+|not found")):
        bl("lp_boot", 30, r"lp: boot done|already")


def media_quiet(fd, secs=40):
    """The K230's cameras, microphone and video buffers to a bench program alone: on the test image leakcam_agent runs
    the capture hook `leakcam_wake cold` ~23-28 s after every boot (its READY to the BL616 test firmware goes
    unanswered); a cam_shot / leakcam_stream started meanwhile got "VB is initialized" / "pools failed" (vb_cases.py
    2026-11-12 01:15, test012 run 2 on 2026-11-11). Stops the agent (no hook later), then waits until no leakcam_wake
    runs. Returns the seconds waited."""
    t, prompt = time.time(), r"msh />\s*$"
    cmd(fd, "killall leakcam_agent", 2, prompt)
    while time.time() - t < secs and "leakcam_wake" in cmd(fd, "ps", 2, prompt):
        time.sleep(0.5)
    return time.time() - t


def _bench_clean():
    """at the end of every process that used the board through these helpers (tests, and the ad-hoc bench scripts:
    2026-11-12, leak checks and photo uploads from a script left a leak alert and a media notification on the phone,
    the harness's finish() never ran): tools/test-runner/phone.py phone_clean()"""
    if not _bl_seen[0]:
        return                                   # the board was never used
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "test-runner"))
        from phone import phone_clean
        phone_clean()
    except Exception as e:                       # noqa: BLE001 - a cleanup never fails the run
        print(f"bench clean: {e!r}", flush=True)


atexit.register(_bench_clean)


def wifi_credentials():
    ssid = psk = None
    for line in open(os.path.expanduser("~/.leakcam_wifi")):
        k, _, v = line.strip().partition("=")
        if k == "ssid":
            ssid = v
        elif k == "psk":
            psk = v
    return ssid, psk
