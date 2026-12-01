"""Single-process locks and monitored child execution for native OCR allocations."""
import fcntl
import os
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
import psutil


@contextmanager
def exclusive_lock(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another worker or OCR job is already running. Only one is allowed.') from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def run_limited(command, *, env, log_file, memory_mb=1536, timeout=180):
    """Kill the whole child process group on excess RSS or timeout; always reap it.

    This is an RSS watchdog, not a kernel hard limit. Docker also enforces a
    cgroup memory ceiling in deployment. Native allocations never stay in the API.
    """
    started = time.monotonic()
    peak = 0
    with Path(log_file).open('wb') as output:
        process = subprocess.Popen(command, env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        tracked = psutil.Process(process.pid)
        try:
            while process.poll() is None:
                try:
                    processes = [tracked, *tracked.children(recursive=True)]
                    rss = 0
                    for child in processes:
                        try:
                            rss += child.memory_info().rss
                        except psutil.NoSuchProcess:
                            pass
                    peak = max(peak, rss)
                except psutil.NoSuchProcess:
                    pass
                if peak > memory_mb*1024*1024:
                    raise RuntimeError(f'OCR stopped at its {memory_mb} MB memory limit. Try a smaller page or manual lookup.')
                if time.monotonic()-started > timeout:
                    raise RuntimeError(f'OCR exceeded its {timeout:g}-second time limit. Page remains readable.')
                time.sleep(.05)
            if process.returncode:
                # Logs may be lengthy, so read only their tail.
                with Path(log_file).open('rb') as log:
                    log.seek(max(0, log.seek(0, 2)-1600))
                    tail = log.read().decode(errors='replace')
                raise RuntimeError(f'OCR process exited with code {process.returncode}: {tail[-700:]}')
            return {'peak_rss_mb': round(peak/1024/1024, 1), 'elapsed_seconds': round(time.monotonic()-started, 2), 'memory_limit_mb': memory_mb}
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait()
