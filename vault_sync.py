import os
import sys
import base64
import sqlite3
import requests

GIST_ID = os.environ.get("GIST_ID", "").strip()
GIST_TOKEN = os.environ.get("GIST_TOKEN", "").strip()
FILES_BINARY = ["sent_matches.db"]
FILES_TEXT = ["dashboard_data.json", "ai_learned_weights.json"]
API_BASE = "".join(["https://", "api.", "github.com", "/gists/"])


def _compact_db(db_path):
    if not os.path.exists(db_path):
        return
    try:
        conn = sqlite3.connect(db_path)
        conn.execute("DELETE FROM live_momentum_state WHERE updated_at < datetime('now', '-12 hours')")
        conn.execute("DELETE FROM sent WHERE sent_at < datetime('now', '-14 days')")
        conn.commit()
        conn.execute("VACUUM")
        conn.close()
    except Exception as e:
        print(f"DB compact note: {e}")


def pull_vault():
    if not GIST_ID or not GIST_TOKEN:
        return
    headers = {
        "Authorization": f"token {GIST_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    r = requests.get(f"{API_BASE}{GIST_ID}", headers=headers, timeout=20)
    if r.status_code != 200:
        return
    g_files = r.json().get("files") or {}

    for fname in FILES_BINARY:
        b64_key = f"{fname}.b64"
        if b64_key in g_files:
            file_info = g_files[b64_key]
            raw_b64 = file_info.get("content") or ""
            if file_info.get("truncated") and file_info.get("raw_url"):
                raw_res = requests.get(file_info["raw_url"], headers=headers, timeout=25)
                if raw_res.status_code == 200:
                    raw_b64 = raw_res.text
            raw_b64 = "".join(raw_b64.split())
            if raw_b64:
                pad = len(raw_b64) % 4
                if pad:
                    raw_b64 += "=" * (4 - pad)
                try:
                    with open(fname, "wb") as f:
                        f.write(base64.b64decode(raw_b64))
                except Exception as dec_err:
                    print(f"Vault decode warning for {fname}: {dec_err}")

    for fname in FILES_TEXT:
        if fname in g_files:
            file_info = g_files[fname]
            txt_content = file_info.get("content") or ""
            if file_info.get("truncated") and file_info.get("raw_url"):
                raw_res = requests.get(file_info["raw_url"], headers=headers, timeout=20)
                if raw_res.status_code == 200:
                    txt_content = raw_res.text
            if txt_content:
                with open(fname, "w", encoding="utf-8") as f:
                    f.write(txt_content)

    print("Vault pulled securely.")


def push_vault():
    if not GIST_ID or not GIST_TOKEN:
        print("ERROR: GIST_ID or GIST_TOKEN is empty!")
        return
    headers = {
        "Authorization": f"token {GIST_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    payload_files = {}
    for fname in FILES_BINARY:
        if os.path.exists(fname):
            _compact_db(fname)
            with open(fname, "rb") as f:
                payload_files[f"{fname}.b64"] = {
                    "content": base64.b64encode(f.read()).decode("utf-8")
                }
    for fname in FILES_TEXT:
        if os.path.exists(fname):
            with open(fname, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    payload_files[fname] = {"content": content}
    print(f"Files ready to push: {list(payload_files.keys())} | Target Gist: {GIST_ID[:6]}...")
    if payload_files:
        res = requests.patch(
            f"{API_BASE}{GIST_ID}",
            headers=headers,
            json={"files": payload_files},
            timeout=25,
        )
        print(f"GitHub Gist API Response: {res.status_code} | {res.text[:120]}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "push":
        push_vault()
    else:
        pull_vault()
