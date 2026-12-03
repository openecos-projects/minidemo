#!/usr/bin/env python3
"""Acquire immutable CX55 compiler artifacts; preserve provenance and file hashes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import urllib.error
import urllib.request


def request(base, endpoint, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(base + endpoint, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("ip/sram/configs.json"))
    parser.add_argument("--out", type=Path, default=Path("build/memory"))
    parser.add_argument("--service", default=os.environ.get("MEMORY_COMPILER_URL"), help="Compiler service base URL; artifacts must be accessible on this host")
    args = parser.parse_args()
    spec = json.loads(args.config.read_text())
    service = args.service or spec.get("service")
    if not service:
        parser.error("set MEMORY_COMPILER_URL or pass --service")
    base = service.rstrip("/")
    args.out.mkdir(parents=True, exist_ok=True)
    catalog = request(base, "/api/catalog")
    (args.out / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n")
    for candidate in spec["candidates"]:
        deadline = time.monotonic() + 1800
        status_url = None
        print("request", json.dumps(candidate), flush=True)
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("Memory compiler did not finish within 30 minutes")
            try:
                reply = request(base, status_url) if status_url else request(
                    base, "/api/artifacts/ensure", candidate)
            except urllib.error.HTTPError as error:
                if error.code == 409:
                    time.sleep(min(10, max(1, int(error.headers.get("Retry-After", "5")))))
                    continue
                if error.code == 404 and status_url:
                    status_url = None
                    continue
                raise RuntimeError(error.read().decode()) from error
            if reply.get("status") == "ready":
                break
            if reply.get("status") == "failed" or reply.get("ok") is False:
                raise RuntimeError(json.dumps(reply))
            status_url = reply.get("statusUrl", status_url)
            if not status_url:
                raise RuntimeError("Unexpected compiler response: " + json.dumps(reply))
            time.sleep(3)
        source = Path(reply["path"])
        target = args.out / reply["name"]
        target.mkdir(exist_ok=True)
        files = []
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            copied = target / relative
            copied.parent.mkdir(parents=True, exist_ok=True)
            # Existing compiler products must be identical, never overwritten silently.
            original_hash = digest(path)
            if copied.exists():
                if digest(copied) != original_hash:
                    raise RuntimeError("Local artifact differs: " + str(copied))
            else:
                shutil.copyfile(path, copied)
            files.append({"path": str(relative), "bytes": copied.stat().st_size,
                          "sha256": original_hash})
        public_reply = {k: v for k, v in reply.items() if k not in ("path", "statusUrl")}
        manifest = {"request": candidate, "response": public_reply,
                    "compiler": catalog["value"]["versions"],
                    "runtime": catalog["value"]["runtime"], "files": files}
        (args.out / (reply["name"] + ".manifest.json")).write_text(
            json.dumps(manifest, indent=2) + "\n")
        print("ready", reply["name"], len(files), "files", flush=True)


if __name__ == "__main__":
    main()
