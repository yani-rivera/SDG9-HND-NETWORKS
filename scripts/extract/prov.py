"""Provenance for an extraction run."""
import hashlib
import json
import os
import platform
import time

SCRIPT_VERSION = "1.2.0"


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


class Provenance:
    def __init__(self, cfg, config_path):
        self.t0 = time.time()
        self.rec = {"stage": "extract", "script_version": SCRIPT_VERSION,
                    "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "python": platform.python_version(),
                    "platform": f"{platform.system()} {platform.machine()}",
                    "config_path": config_path, "config_sha256": sha256(config_path),
                    "city": cfg["city"], "source": cfg["source"], "steps": [], "files": {}}

    def file(self, label, path):
        if path and os.path.exists(path):
            self.rec["files"][label] = {"path": path, "sha256": sha256(path),
                                        "bytes": os.path.getsize(path)}

    def step(self, name, cmd=None, seconds=None, note=None):
        self.rec["steps"].append({k: v for k, v in {"name": name, "command": cmd,
                                  "seconds": seconds, "note": note}.items() if v is not None})

    def write(self, path):
        self.rec["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.rec["runtime_s"] = round(time.time() - self.t0, 1)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.rec, fh, indent=2, ensure_ascii=False, default=str)
        return path
