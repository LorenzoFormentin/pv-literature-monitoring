"""Exercise the real SMTP protocol and process deadline without an external endpoint."""

import json
import socketserver
import sys
import threading
from contextlib import contextmanager
from time import monotonic, sleep

import pytest

from app import support_smtp


@contextmanager
def slow_smtp(monkeypatch, phase_delay, final_delay):
    data_received = threading.Event()
    connection_closed = threading.Event()
    phases = []

    class SlowServer(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(8)
            try:
                self.wfile.write(b"220 T27 synthetic\r\n")
                for command in (b"EHLO", b"MAIL", b"RCPT", b"DATA"):
                    line = self.rfile.readline()
                    if not line:
                        return
                    assert line.upper().startswith(command)
                    phases.append(command)
                    sleep(phase_delay)
                    self.wfile.write(b"354 Data\r\n" if command == b"DATA" else b"250 OK\r\n")
                for line in self.rfile:
                    if line == b".\r\n":
                        data_received.set()
                        sleep(final_delay)
                        self.wfile.write(b"250 Captured\r\n")
                        break
                assert not self.rfile.read(1)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                connection_closed.set()

    with socketserver.TCPServer(("127.0.0.1", 0), SlowServer) as server:
        runner = threading.Thread(target=server.handle_request, daemon=True)
        runner.start()
        spawn = support_smtp.subprocess.Popen
        port = server.server_address[1]
        child = (
            "import sys; from app import support_smtp as smtp; "
            f"smtp.MAILPIT_IP='127.0.0.1'; smtp.MAILPIT_PORT={port}; "
            "smtp.run_attempt(float(sys.argv[1]))"
        )

        def redirect_child(args, **kwargs):
            assert args[:3] == [sys.executable, "-m", "app.support_smtp"]
            return spawn([sys.executable, "-c", child, args[3]], **kwargs)

        monkeypatch.setattr(support_smtp.subprocess, "Popen", redirect_child)
        try:
            yield phases, data_received
        finally:
            assert connection_closed.wait(8)
            runner.join()


@pytest.mark.parametrize(
    ("phase_delay", "final_delay", "outcome"),
    [
        (1.35, 0, support_smtp.Outcome.DEADLINE),
        (0.25, 3, support_smtp.Outcome.FINAL_REPLY_LOST),
        (0.9, 3, support_smtp.Outcome.DEADLINE),
    ],
)
def test_smtp_total_deadline(monkeypatch, phase_delay, final_delay, outcome):
    with slow_smtp(monkeypatch, phase_delay, final_delay) as (phases, data_received):
        start = monotonic()
        result = support_smtp.send_bounded(b"Subject: Synthetic\r\n\r\nReview sentinel\r\n")
        elapsed = monotonic() - start
        print(json.dumps({"result": result, "elapsed_s": round(elapsed, 3)}))
        assert result is outcome
        assert (
            elapsed < support_smtp.ATTEMPT_TIMEOUT
        )  # Includes process creation, termination and reaping.
        assert phases == [b"EHLO", b"MAIL", b"RCPT", b"DATA"]
        assert data_received.is_set() is (final_delay > 0)


def test_smtp_child_exits_without_a_parent_timeout(monkeypatch):
    with slow_smtp(monkeypatch, 0.9, 3) as (_, data_received):
        started = monotonic()
        command = [
            sys.executable,
            "-m",
            "app.support_smtp",
            str(started + support_smtp.ATTEMPT_TIMEOUT - support_smtp.PROCESS_CLEANUP_RESERVE),
        ]
        # The launcher waits longer than the attempt budget; the child must stop by itself.
        with support_smtp.subprocess.Popen(
            command,
            stdin=support_smtp.subprocess.PIPE,
            stdout=support_smtp.subprocess.PIPE,
        ) as process:
            process.communicate(b"Subject: Synthetic\r\n\r\nReview sentinel\r\n", timeout=8)
        assert data_received.is_set()
        assert process.returncode == support_smtp.DEADLINE_EXIT
        elapsed = monotonic() - started
        print(json.dumps({"result": "child_watchdog", "elapsed_s": round(elapsed, 3)}))
        assert elapsed < support_smtp.ATTEMPT_TIMEOUT
