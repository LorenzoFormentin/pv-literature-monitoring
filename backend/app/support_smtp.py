"""One SMTP attempt in a bounded child process, with a content-free result."""

import os
import smtplib
import subprocess
import sys
from enum import StrEnum
from threading import Timer
from time import monotonic

MAILPIT_IP = "172.30.27.2"
MAILPIT_PORT = 1025
SENDER = "literature-monitoring@example.invalid"
RECIPIENT = "support@example.invalid"
ATTEMPT_TIMEOUT = 5.0
PROCESS_CLEANUP_RESERVE = 0.15
DEADLINE_EXIT = 124


class Outcome(StrEnum):
    ACCEPTED = "accepted"
    CONNECTION = "connection_error"
    BEFORE_DATA_TIMEOUT = "before_data_timeout"
    TEMPORARY = "smtp_temporary"
    PERMANENT = "smtp_permanent"
    DATA_INTERRUPTED = "data_interrupted"
    FINAL_REPLY_LOST = "final_reply_lost"
    DEADLINE = "attempt_deadline"
    UNKNOWN = "attempt_unknown"
    LEASE_EXPIRED = "lease_expired"


RETRYABLE = {Outcome.CONNECTION, Outcome.BEFORE_DATA_TIMEOUT, Outcome.TEMPORARY}
UNCERTAIN = {
    Outcome.DATA_INTERRUPTED,
    Outcome.FINAL_REPLY_LOST,
    Outcome.DEADLINE,
    Outcome.UNKNOWN,
    Outcome.LEASE_EXPIRED,
}


class MailpitSMTP(smtplib.SMTP):
    """Distinguish a write interruption from a missing final DATA reply."""

    write_finished = False

    def send(self, data):
        super().send(data)
        if isinstance(data, bytes):
            self.write_finished = True


def rejected(code: int) -> Outcome:
    if 400 <= code < 500:
        return Outcome.TEMPORARY
    if 500 <= code < 600:
        return Outcome.PERMANENT
    return Outcome.UNKNOWN


def deliver(message: bytes) -> Outcome:
    in_data = False
    smtp = MailpitSMTP(timeout=2, local_hostname="literature-monitoring.example.invalid")
    try:
        code, _ = smtp.connect(MAILPIT_IP, MAILPIT_PORT)
        if code != 220:
            return rejected(code)
        smtp.ehlo_or_helo_if_needed()
        for command, address in ((smtp.mail, SENDER), (smtp.rcpt, RECIPIENT)):
            code, _ = command(address)
            if code not in {250, 251}:
                return rejected(code)
        in_data = True
        code, _ = smtp.data(message)
        return Outcome.ACCEPTED if code == 250 else rejected(code)
    except smtplib.SMTPResponseException as exc:
        return rejected(exc.smtp_code)
    except (OSError, smtplib.SMTPException) as exc:
        if in_data:
            return Outcome.FINAL_REPLY_LOST if smtp.write_finished else Outcome.DATA_INTERRUPTED
        if isinstance(exc, TimeoutError) or isinstance(exc.__cause__, TimeoutError):
            return Outcome.BEFORE_DATA_TIMEOUT
        return Outcome.CONNECTION
    finally:
        smtp.close()


def send_bounded(message: bytes) -> Outcome:
    # Count process startup against the same deadline and reserve time to reap the child.
    deadline = monotonic() + ATTEMPT_TIMEOUT - PROCESS_CLEANUP_RESERVE
    try:
        with subprocess.Popen(
            [sys.executable, "-m", "app.support_smtp", str(deadline)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                output, _ = process.communicate(message, timeout=max(0, deadline - monotonic()))
            except BaseException as exc:
                process.kill()
                process.wait()
                if isinstance(exc, subprocess.TimeoutExpired):
                    return Outcome.DEADLINE
                raise
            if process.returncode == DEADLINE_EXIT:
                return Outcome.DEADLINE
            if process.returncode != 0:
                return Outcome.UNKNOWN
            return Outcome(output.decode().strip())
    except (OSError, ValueError):
        return Outcome.UNKNOWN


def run_attempt(deadline: float) -> None:
    # If the worker exits abruptly, the child stops independently of its parent.
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise SystemExit(DEADLINE_EXIT)
    watchdog = Timer(remaining, os._exit, args=(DEADLINE_EXIT,))
    watchdog.daemon = True
    watchdog.start()
    try:
        print(deliver(sys.stdin.buffer.read(32_768)).value, flush=True)
    finally:
        watchdog.cancel()


if __name__ == "__main__":
    run_attempt(float(sys.argv[1]))
