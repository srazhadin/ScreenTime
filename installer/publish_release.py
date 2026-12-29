"""
Developer CLI to publish a Screen Time installer release to Cloudflare Worker + KV + D1.

Usage:
  python -B installer/publish_release.py --version 4.2.0 --file release/ScreenTime_Setup_v4.2.exe --notes "Новые фишки..."
"""

import argparse
import hashlib
import json
import math
import os
import ssl
import sys
import urllib.error
import urllib.request

import certifi

DEFAULT_SERVER = "https://screentime-friends.geolabauthkey.workers.dev"
DEFAULT_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".release_key")
CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB per KV chunk (under Cloudflare KV 25 MB / Worker limits)


def compute_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(65536)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest().lower()


def main():
    parser = argparse.ArgumentParser(description="Publish Screen Time OTA release")
    parser.add_argument("--version", required=True, help="Release version, e.g. 4.1.0")
    parser.add_argument("--file", required=True, help="Path to built installer EXE")
    parser.add_argument("--notes", default="", help="Release notes shown to users")
    parser.add_argument("--server", default=DEFAULT_SERVER, help="Worker base URL")
    parser.add_argument("--key", default="", help="Admin key (defaults to installer/.release_key)")
    parser.add_argument("--mandatory", action="store_true", help="Mark release as mandatory")
    args = parser.parse_args()

    file_path = os.path.abspath(args.file)
    if not os.path.exists(file_path):
        print(f"ERROR: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)

    admin_key = (args.key or "").strip()
    if not admin_key and os.path.exists(DEFAULT_KEY_FILE):
        with open(DEFAULT_KEY_FILE, "r", encoding="utf-8") as kf:
            admin_key = kf.read().strip()
    if not admin_key:
        print("ERROR: Admin key missing. Pass --key or create installer/.release_key", file=sys.stderr)
        sys.exit(1)

    size_bytes = os.path.getsize(file_path)
    sha256 = compute_sha256(file_path)
    chunk_count = max(1, math.ceil(size_bytes / CHUNK_SIZE))
    filename = os.path.basename(file_path)
    server = args.server.rstrip("/")
    ctx = ssl.create_default_context(cafile=certifi.where())

    print(f"Publishing {filename} v{args.version} ({size_bytes} bytes, {chunk_count} chunks, sha256={sha256[:12]}...)")

    with open(file_path, "rb") as f:
        for idx in range(chunk_count):
            chunk_data = f.read(CHUNK_SIZE)
            url = f"{server}/api/admin/releases/{args.version}/chunk/{idx}"
            req = urllib.request.Request(
                url,
                data=chunk_data,
                headers={
                    "User-Agent": "ScreenTimePublisher/4.1",
                    "X-Admin-Key": admin_key,
                    "Content-Type": "application/octet-stream",
                },
                method="PUT",
            )
            with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                print(f"  Chunk {idx + 1}/{chunk_count}: {res.get('bytes')} bytes -> OK")

    pub_req = urllib.request.Request(
        f"{server}/api/admin/releases/publish",
        data=json.dumps({
            "version": args.version,
            "notes": args.notes,
            "filename": filename,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "chunk_count": chunk_count,
            "is_mandatory": bool(args.mandatory),
        }, ensure_ascii=False).encode("utf-8"),
        headers={
            "User-Agent": "ScreenTimePublisher/4.1",
            "X-Admin-Key": admin_key,
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    with urllib.request.urlopen(pub_req, timeout=30, context=ctx) as resp:
        pub_res = json.loads(resp.read().decode("utf-8"))
        print("PUBLISHED_OK:", json.dumps(pub_res, ensure_ascii=False))


if __name__ == "__main__":
    main()
