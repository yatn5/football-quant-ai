import os
import sys
import base64
import requests

GIST_ID = os.environ.get("GIST_ID", "").strip()
GIST_TOKEN = os.environ.get("GIST_TOKEN", "").strip()
FILES_BINARY = ["sent_matches.db"]
FILES_TEXT = ["dashboard_data.json", "ai_learned_weights.json"]
API_BASE = "".join(["https://", "api.", "github.com", "/gists/"])


def pull_vault():
    if not GIST_ID or not GIST_TOKEN:
        return
    headers = {
        "Authorization": f"token {GIST_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    r = requests.get(f"{API_BASE}{GIST_ID}", headers=headers, timeout=15)
    if r.status_code != 200:
        return
    g_files = r.json().get("files") or {}
    for fname in FILES_BINARY:
        b64_key = f"{fname}.b64"
        if b64_key in g_files and g_files[b64_key].get("content"):
            with open(fname, "wb") as f:
                f.write(base64.b64decode(g_files[b64_key]["content"]))
    for fname in FILES_TEXT:
        if fname in g_files and g_files[fname].get("content"):
            with open(fname, "w", encoding="utf-8") as f:
                f.write(g_files[fname]["content"])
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
            timeout=20,
        )
        print(f"GitHub Gist API Response: {res.status_code} | {res.text[:120]}")



if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "push":
        push_vault()
    else:
        pull_vault()
