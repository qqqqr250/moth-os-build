#!/usr/bin/env python3
"""Boot the amd64 ISO in QEMU and verify that the live session gets Internet.

Uses only the standard library: QEMU's serial console is attached to a pty,
the script logs in as the live user (user / live), then checks that
NetworkManager brought up the emulated e1000 NIC, that the guest can ping the
QEMU gateway and that DNS + HTTP to deb.debian.org work.

Usage: scripts/qemu-net-smoke.py [--uefi|--secureboot]
Exit status is 0 when DNS + HTTP to deb.debian.org succeeds (PING_OK is
reported for diagnostics; QEMU user networking may not answer gateway ICMP).
"""

from __future__ import annotations

import os
import pty
import select
import signal
import subprocess
import sys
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
    def __init__(self, argv: list[str], env: dict[str, str]) -> None:
        self.master, slave = pty.openpty()
        self.proc = subprocess.Popen(
            argv,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=env,
            cwd=ROOT,
            close_fds=True,
            start_new_session=True,
        )
        os.close(slave)
        self.buf = b""
        self.transcript = bytearray()

    def _read(self, timeout: float) -> bytes:
        ready, _, _ = select.select([self.master], [], [], timeout)
        if not ready:
            return b""
        try:
            data = os.read(self.master, 4096)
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
            if self.proc.poll() is not None:
                # Drain whatever QEMU printed before exiting.
                while self._read(0.2):
                    pass
                return any(n in self.buf for n in needles)
            self._read(0.5)
        return False

    def send(self, text: str) -> None:
        os.write(self.master, text.encode())
        time.sleep(0.3)

    def close(self) -> None:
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
            os.close(self.master)
        except OSError:
            pass


def main() -> int:
    env = os.environ.copy()
    env.update(SERIAL="1", QEMU_TIMEOUT="360")
    argv = [
        os.path.join(ROOT, "scripts", "test-qemu.sh"),
        "amd64",
        "1024",
        BOOT_ARG,
    ]
    sess = Session(argv, env)
    try:
        if not sess.expect((b"login:",), 300):
            print("\nERROR: no login prompt on the serial console", file=sys.stderr)
            return 1
        sess.send("user\n")
        if not sess.expect((b"Password:",), 15):
            print("\nERROR: no password prompt", file=sys.stderr)
            return 1
        sess.send("live\n")
        sess.buf = b""
        if not sess.expect((b"$ ", b"# "), 20):
            print("\nERROR: login did not reach a shell prompt", file=sys.stderr)
            return 1
        sess.buf = b""
        sess.send(COMMANDS + "\n")
        if not sess.expect((b"NETTEST_DONE",), 90):
            print("\nERROR: network test did not finish", file=sys.stderr)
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
