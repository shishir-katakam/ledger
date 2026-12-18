"""Small local scenario measurement. Disposable DB, independent requests via HTTP."""

import json
import math
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import httpx

root = Path(__file__).parent
title = (root / "name.txt").read_text().strip()
with tempfile.TemporaryDirectory() as t:
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, "manage.py", "demo", "--port", str(port)],
        env=dict(
            os.environ, DB_PATH=t + "/test.db", PUBLIC_ORIGIN="", SECURE_COOKIE="0"
        ),
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", timeout=30, trust_env=False
        ) as client:
            for i in range(200):
                try:
                    client.get("/health").raise_for_status()
                    break
                except httpx.TransportError:
                    time.sleep(0.1)
            client.post("/auth", json=dict(guest=True)).raise_for_status()

            for block in range(20):
                facts = [
                    {
                        "title": f"Component {i}",
                        "body": f"Run the database replication task for team {i} in Mumbai with one read replica. Retain backups for 15 days.",
                        "source": "Architecture review",
                    }
                    for i in range(block * 12, block * 12 + 12)
                ]
                client.post(
                    "/api", json={"action": "write", "space": "Scale", "facts": facts}
                ).raise_for_status()

            def exercise(i):
                start = time.perf_counter()
                out = (
                    client.post(
                        "/api",
                        json={
                            "action": "compile",
                            "space": "Scale",
                            "query": "Database replication for team " + str(i),
                            "budget": 8192,
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                assert len(out["ranking"]) == 240 and 7800 <= out["used"] <= 8192
                return (time.perf_counter() - start) * 1000

            exercise(0)
            n = 10
            concurrency = 1
            start = time.perf_counter()
            with ThreadPoolExecutor(concurrency) as pool:
                results = sorted(pool.map(exercise, range(n)))
            elapsed = time.perf_counter() - start
            print(
                json.dumps(
                    dict(
                        app=title,
                        workload="240 memories, 8192-token context, varying queries",
                        scenarios=len(results),
                        concurrency=concurrency,
                        total_s=round(elapsed, 2),
                        median_ms=round(statistics.median(results), 2),
                        p95_ms=round(results[math.ceil(n * 0.95) - 1], 2),
                        max_ms=round(max(results), 2),
                    ),
                    indent=2,
                )
            )
    finally:
        proc.terminate()
        proc.wait()
