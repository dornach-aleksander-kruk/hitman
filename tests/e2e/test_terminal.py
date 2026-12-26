"""Run the installed command in a real pseudo-terminal and drive it with the keyboard."""

import fcntl
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

import pyte
import pytest

from hitman.models import Environment, Request
from hitman.storage import Storage

COLUMNS, ROWS = 120, 40


class Terminal:
    def __init__(self, *args: str) -> None:
        self.screen = pyte.Screen(COLUMNS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.fd, child = pty.openpty()
        fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
        command = Path(sys.executable).with_name("hitman")
        self.process = subprocess.Popen(
            [command, *args],
            stdin=child,
            stdout=child,
            stderr=child,
            env={**os.environ, "TERM": "xterm-256color"},
            start_new_session=True,
        )
        os.close(child)

    def press(self, *keys: str) -> None:
        """Press keys one at a time, like a person: focus changes are not instant."""
        for key in keys:
            os.write(self.fd, key.encode())
            settled = time.monotonic() + 0.3
            while time.monotonic() < settled:
                self._read()

    def _read(self) -> None:
        if select.select([self.fd], [], [], 0.05)[0]:
            try:
                self.stream.feed(os.read(self.fd, 65536))
            except OSError:  # Linux reports a closed terminal as EIO
                time.sleep(0.05)

    def wait_for(self, text: str, *, gone: bool = False, timeout: float = 10) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._read()
            if (text in "\n".join(self.screen.display)) != gone:
                return
        pytest.fail(
            f"{text!r} {'still' if gone else 'not'} shown:\n" + "\n".join(self.screen.display)
        )

    def wait_for_exit(self, timeout: float = 10) -> int:
        deadline = time.monotonic() + timeout
        while self.process.poll() is None and time.monotonic() < deadline:
            self._read()
        assert self.process.returncode is not None, "hitman did not exit"
        return self.process.returncode

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        os.close(self.fd)


def test_open_saved_request_send_and_quit(tmp_path, server_url):
    storage = Storage(tmp_path)
    storage.save_environment(Environment("dev", {"base": server_url}))
    storage.save_request("api", Request(name="List users", url="{{base}}/users"))
    terminal = Terminal("--dir", str(tmp_path))
    try:
        terminal.wait_for("List users")
        terminal.wait_for(">_")  # the logo, until there is a response
        terminal.press("\x1bOS")  # F4: focus the request list
        terminal.press("\x1b[B", "\x1b[B", "\r")  # down to the request, open it
        terminal.wait_for("{{base}}/users")
        terminal.press("\x12")  # Ctrl+R without an environment
        terminal.wait_for("Unresolved variables: base")

        terminal.press("\x1b[Z")  # Shift+Tab to the environment list
        terminal.press("\r")
        terminal.wait_for("dev")
        terminal.press("\x1b[B", "\r")
        terminal.wait_for("No environment", gone=True)  # the list has closed
        terminal.press("\x12")
        terminal.wait_for("201 Created")
        terminal.wait_for('"path": "/users"')
        terminal.wait_for(">_", gone=True)

        terminal.press("\x11")  # Ctrl+Q
        assert terminal.wait_for_exit() == 0
    finally:
        terminal.close()
