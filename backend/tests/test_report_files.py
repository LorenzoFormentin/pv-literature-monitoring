import os
import subprocess
import sys

import pytest

from app.case_reports import _bytes, _file


@pytest.mark.parametrize("key", ["../report.docx", "/tmp/report.docx", r"C:\report.docx"])
def test_report_key_cannot_reference_arbitrary_paths(tmp_path, key):
    with pytest.raises(OSError, match="storage key"):
        _file(tmp_path, key)


def test_directory_is_rejected_as_report(tmp_path):
    with pytest.raises(OSError):
        _bytes(tmp_path)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX FIFO behavior")
def test_fifo_and_symlink_are_rejected_without_blocking(tmp_path):
    directory = tmp_path / "reports"
    directory.mkdir()
    fifo = directory / ("1-" + "a" * 32 + ".docx")
    os.mkfifo(fifo)
    link = directory / ("2-" + "b" * 32 + ".docx")
    link.symlink_to(fifo)
    with pytest.raises(OSError, match="storage path"):
        _file(tmp_path, link.name)
    check = """
import sys
from pathlib import Path
from app.case_reports import _bytes
try:
    _bytes(Path(sys.argv[1]))
except OSError as error:
    assert str(error) == "Invalid report file type"
else:
    raise AssertionError("FIFO accepted as a report")
"""
    subprocess.run([sys.executable, "-c", check, str(fifo)], check=True, timeout=15)
