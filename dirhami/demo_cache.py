"""The public demo files never change, so they are read once when the image is built
(on GitHub), not on the server each time someone taps the demo.

Only the files in demo/croydon are cached here: they are public data. A customer's own
files are never written anywhere unencrypted.

    python -m dirhami.demo_cache      (run by the Dockerfile)
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os

from . import ingest

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo", "croydon")
PLACE = "d__demo_doc__"  # stands in for the document id, which is new for every upload


def _path(fn: str) -> str:
    return os.path.join(FOLDER, fn + ".parsed.json.gz")


def build() -> list[str]:
    done = []
    for fn in sorted(os.listdir(FOLDER)):
        if not fn.endswith(".csv"):
            continue
        with open(os.path.join(FOLDER, fn), "rb") as f:
            data = f.read()
        result = ingest.ingest(fn, data, PLACE)
        with gzip.open(_path(fn), "wt", encoding="utf-8") as out:
            json.dump({"sha256": hashlib.sha256(data).hexdigest(), "result": result}, out, ensure_ascii=False, default=str)
        done.append(fn)
    return done


def load(fn: str, data: bytes, doc_id: str) -> dict | None:
    """The parsed file, if it was prepared and is exactly this file; otherwise None (read it normally)."""
    p = _path(os.path.basename(fn))
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            text = f.read()
        obj = json.loads(text.replace(PLACE, doc_id))
    except Exception:  # noqa: BLE001 - a damaged cache is ignored
        return None
    return obj["result"] if obj.get("sha256") == hashlib.sha256(data).hexdigest() else None


if __name__ == "__main__":
    print("prepared:", ", ".join(build()))
