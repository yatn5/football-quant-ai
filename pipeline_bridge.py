import os
import re
import time
import base64
import queue
import threading
import requests


def _clean_env(name):
    val = os.environ.get(name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


ADVISOR_ENDPOINT = base64.b64decode(
    "aHR0cHM6Ly9mb290YmFsbC1xdWFudC1haS1laWdodC52ZXJjZWwuYXBwL2FwaS9hZHZpc29y"
).decode()

_SIGNAL_QUEUE = queue.Queue(maxsize=150)
_WORKER_STARTED = False
_WORKER_LOCK = threading.Lock()


def _queue_worker():
    while True:
        item = _SIGNAL_QUEUE.get()
        if item is None:
            break
        signal_text, source_tag = item
        secret = _clean_env("PIPELINE_SECRET")
        if secret and signal_text:
            payload = {
                "pipeline_secret": secret,
                "source_tag": source_tag,
                "raw_signal": str(signal_text).strip(),
            }
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "QuantBridge/2.0",
            }
            for attempt in range(3):
                try:
                    r = requests.post(
                        ADVISOR_ENDPOINT, json=payload, headers=headers, timeout=25
                    )
                    if r.status_code == 200:
                        break
                except Exception:
                    pass
                time.sleep(1.5 * (attempt + 1))
            time.sleep(0.8)
        _SIGNAL_QUEUE.task_done()


def _ensure_worker():
    global _WORKER_STARTED
    with _WORKER_LOCK:
        if not _WORKER_STARTED:
            t = threading.Thread(target=_queue_worker, daemon=False)
            t.start()
            _WORKER_STARTED = True


def dispatch_raw_signal_to_advisor(signal_text, source_tag="RAW_ENGINE"):
    if not signal_text or not _clean_env("PIPELINE_SECRET"):
        return
    try:
        _ensure_worker()
        _SIGNAL_QUEUE.put_nowait((str(signal_text).strip(), str(source_tag)))
    except Exception:
        pass


def flush_advisor_queue():
    try:
        if not _SIGNAL_QUEUE.empty():
            _SIGNAL_QUEUE.join()
    except Exception:
        pass
