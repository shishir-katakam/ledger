"""Verify a context file offline using its matching review. No server or database needed."""

import hashlib
import os
import json
import shutil
import tempfile
from pathlib import Path
import tiktoken

root = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as cache:
    filename = hashlib.sha1(
        b"https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
    ).hexdigest()
    shutil.copyfile(
        root / "models" / "cl100k_base.tiktoken", os.path.join(cache, filename)
    )
    old_cache = os.environ.get("TIKTOKEN_CACHE_DIR")
    os.environ["TIKTOKEN_CACHE_DIR"] = cache
    enc = tiktoken.get_encoding("cl100k_base")
    if old_cache is None:
        os.environ.pop("TIKTOKEN_CACHE_DIR")
    else:
        os.environ["TIKTOKEN_CACHE_DIR"] = old_cache


def tokenize(s):
    return len(enc.encode_ordinary(s))


def verify(payload, report):
    def require(ok, reason):
        if not ok:
            raise ValueError(reason)

    require(
        isinstance(report, dict) and report.get("format") == "ledger.context.v1",
        "Unsupported review format.",
    )
    require(
        hashlib.sha256(payload).hexdigest() == report.get("sha256"),
        "The JSONL bytes do not match this review.",
    )
    text = payload.decode("utf-8")
    used = tokenize(text)
    require(
        report["encoding"] == "cl100k_base"
        and type(report["used"]) == int
        and type(report["budget"]) == int
        and used == report["used"]
        and used <= report["budget"] <= 8192
        and report["budget"] >= 32,
        "Token budget check failed.",
    )
    rows = text.split("\n") if text else []
    records = [m for m in report["ranking"] if m["included"]]
    require(len(rows) == len(records), "Unexpected number of records.")
    seen = set()
    for line, match in zip(rows, records):
        data = json.loads(line)
        require(
            isinstance(data, dict)
            and all(
                isinstance(data.get(k), str)
                for k in ("topic", "decision", "source", "revision")
            ),
            "Invalid record.",
        )
        require(
            data["revision"] == match["ref"]
            and match["ref"] not in seen
            and data["topic"] == match["title"]
            and data["source"] == match["source"]
            and tokenize(line) == match["tokens"],
            "Record or source mismatch.",
        )
        seen.add(match["ref"])
    return len(rows), used


if __name__ == "__main__":
    import argparse

    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("context", type=Path)
    args.add_argument("review", type=Path)
    x = args.parse_args()
    try:
        count, used = verify(x.context.read_bytes(), json.loads(x.review.read_bytes()))
    except (TypeError, KeyError, ValueError, OSError) as exc:
        args.exit(1, f"Verification failed. {exc}\n")
    print(
        f"Verified {count} records and {used} tokens. File digest, sources, order and budget match."
    )
