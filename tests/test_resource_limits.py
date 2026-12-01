import os
import sys
import time
import pytest
from reader.resources import exclusive_lock, run_limited


def test_ocr_lock_prevents_overlapping_jobs(tmp_path):
    with exclusive_lock(tmp_path/'ocr.lock'):
        with pytest.raises(RuntimeError, match='Only one'):
            with exclusive_lock(tmp_path/'ocr.lock'):
                pass
    # Lock is released even after a failure.
    with exclusive_lock(tmp_path/'ocr.lock'):
        pass


def test_watchdog_stops_native_size_allocations(tmp_path):
    started=time.monotonic()
    with pytest.raises(RuntimeError,match='memory limit'):
        run_limited([sys.executable,'-c','import time; blocks=[]\nfor i in range(24):\n blocks.append(bytearray(8*1024*1024)); time.sleep(.025)\ntime.sleep(10)'],env=os.environ.copy(),log_file=tmp_path/'memory.log',memory_mb=64,timeout=10)
    assert time.monotonic()-started<5


def test_watchdog_stops_a_stuck_job(tmp_path):
    with pytest.raises(RuntimeError,match='time limit'):
        run_limited([sys.executable,'-c','import time; time.sleep(10)'],env=os.environ.copy(),log_file=tmp_path/'timeout.log',memory_mb=128,timeout=.15)


def test_successful_child_reports_peak_memory(tmp_path):
    metrics=run_limited([sys.executable,'-c','import time; a=bytearray(16*1024*1024); time.sleep(.15)'],env=os.environ.copy(),log_file=tmp_path/'success.log',memory_mb=128,timeout=5)
    assert 16 < metrics['peak_rss_mb'] < 128
