#!/usr/bin/env python3
"""Boot the amd64 ISO in QEMU and verify that the live session gets Internet.

The serial console is exposed on a unix socket (test-qemu.sh SERIAL_SOCK), so
no pty/terminal is involved: QEMU runs detached and the script talks to the
guest's ttyS0 over the socket. It logs in as the live user (user / live),
then checks that NetworkManager brought up the emulated e1000 NIC, that DNS
works and that HTTP to deb.debian.org succeeds.

Usage: scripts/qemu-net-smoke.py [--uefi|--secureboot]
Exit status is 0 when DNS + HTTP to deb.debian.org succeeds (PING_OK is
reported for diagnostics; QEMU user networking may not answer gateway ICMP).
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT_ARG = sys.argv[1] if len(sys.argv) > 1 else "--uefi"

COMMANDS = (
    "echo NETTEST_START; "
    "ip -br a; "
    "nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device status; "
    "cat /etc/resolv.conf; "
    "ping -c 1 -W 3 10.0.2.2 >/dev/null 2>&1 && echo PING_OK || echo PING_FAIL; "
    "curl -fsS --max-time 10 http://deb.debian.org/debian/dists/bookworm/Release "
    ">/dev/null && echo HTTP_OK || echo HTTP_FAIL; "
    "echo NETTEST_DONE"
)


class Session:
    def __init__(self, argv: list[str], env: dict[str, str], sock_path: str) -> None:
        self.sock_path = sock_path
        self.err = tempfile.TemporaryFile()
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=self.err,
            stderr=self.err,
            env=env,
            cwd=ROOT,
            close_fds=True,
            start_new_session=True,
        )
        self.conn: socket.socket | None = None
        self.buf = b""
        self.transcript = bytearray()
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if os.path.exists(sock_path):
                try:
                    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    conn.connect(sock_path)
                    self.conn = conn
                    break
                except OSError:
                    pass
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)

    def dump_qemu_log(self) -> None:
        try:
            self.err.seek(0)
            text = self.err.read().decode("utf-8", "replace")
        except OSError:
            return
        if text.strip():
            print("--- qemu output ---", file=sys.stderr)
            print(text[-4000:], file=sys.stderr)

    def _read(self, timeout: float) -> bytes:
        if self.conn is None:
            time.sleep(timeout)
            return b""
        self.conn.settimeout(timeout)
        try:
            data = self.conn.recv(4096)
        except socket.timeout:
            return b""
        except OSError:
            return b""
        if data:
            self.buf += data
            self.transcript += data
            sys.stdout.write(data.decode("utf-8", "replace"))
            sys.stdout.flush()
        return data

    def expect(self, needles: tuple[bytes, ...], timeout: float) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if any(n in self.buf for n in needles):
                return True
            if self.proc.poll() is not None and self.conn is None:
                return False
            self._read(0.5)
        return any(n in self.buf for n in needles)

    def send(self, text: str) -> None:
        if self.conn is not None:
            self.conn.sendall(text.encode())
            time.sleep(0.3)

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except OSError:
                pass
        if self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    self.proc.kill()
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass


def main() -> int:
    sock_path = os.path.join(tempfile.gettempdir(), f"moth-net-{os.getpid()}.sock")
    env = os.environ.copy()
    env.update(QEMU_TIMEOUT="360", SERIAL_SOCK=sock_path)
    argv = [
        os.path.join(ROOT, "scripts", "test-qemu.sh"),
        "amd64",
        "1024",
        BOOT_ARG,
    ]
    sess = Session(argv, env, sock_path)
    try:
        if sess.conn is None:
            print("\nERROR: could not connect to the QEMU serial socket", file=sys.stderr)
            sess.dump_qemu_log()
            return 1
        if not sess.expect((b"login:",), 300):
            print("\nERROR: no login prompt on the serial console", file=sys.stderr)
            sess.dump_qemu_log()
            return 1
        sess.send("user\n")
        if not sess.expect((b"Password:",), 15):
            print("\nERROR: no password prompt", file=sys.stderr)
            sess.dump_qemu_log()
            return 1
        sess.send("live\n")
        sess.buf = b""
        if not sess.expect((b"$ ", b"# "), 20):
            print("\nERROR: login did not reach a shell prompt", file=sys.stderr)
            sess.dump_qemu_log()
            return 1
        sess.buf = b""
        sess.send(COMMANDS + "\n")
        if not sess.expect((b"NETTEST_DONE",), 90):
            print("\nERROR: network test did not finish", file=sys.stderr)
            sess.dump_qemu_log()
            return 1
        tail = sess.transcript.decode("utf-8", "replace")
        ok_ping = "PING_OK" in tail
        ok_http = "HTTP_OK" in tail
        print(f"\n== network smoke ({BOOT_ARG}): ping={ok_ping} http={ok_http}")
        # QEMU user-mode networking does not always answer ICMP to 10.0.2.2,
        # so HTTP through DNS + TCP is the authoritative check.
        return 0 if ok_http else 1
    finally:
        sess.close()


if __name__ == "__main__":
    raise SystemExit(main())
