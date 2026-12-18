"""A small transparent fixture benchmark, not a statistical quality claim."""

import json
import os
import tempfile

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DB_PATH=tmp.name + "/eval.db", ALLOW_DEMO="1", SECURE_COOKIE="0", PUBLIC_ORIGIN=""
)
from app import app, terms
from fastapi.testclient import TestClient

client = TestClient(app)
client.post("/auth", json={"guest": True}).raise_for_status()


def call(**fields):
    r = client.post("/api", json=fields)
    r.raise_for_status()
    return r.json()


rows = call(action="list")["rows"]
questions = [
    ("Are inactive accounts removed automatically?", "Retention"),
    ("Which city will host early users?", "Launch region"),
    ("How much do customers have to pay?", "Pricing"),
    ("What happens when a login invitation expires?", "Authentication"),
    ("Where do we keep uploaded assets?", "Storage"),
    ("How does the editor fit a small phone screen?", "Mobile layout"),
    ("Which fonts and colors are we using?", "Visual system"),
    ("Who gets invited to the pilot?", "Beta access"),
    ("passwordless email links", "Authentication"),
    ("PostgreSQL", "Storage"),
    ("visual system", "Visual system"),
    ("private beta in Mumbai", "Launch region"),
]
questions += [
    ("Where are files persisted?", "Storage"),
    ("Which market are we launching in?", "Launch region"),
    ("What happens to data after three months of inactivity?", "Retention"),
    ("Which shade should our backgrounds be?", "Visual system"),
    ("Do people need passwords to sign in?", "Authentication"),
    ("What is the recurring fee?", "Pricing"),
    ("Where are the controls on a smartphone?", "Mobile layout"),
    ("How many designers will try the pre-release?", "Beta access"),
]
totals = {"lexical_top1": 0, "hybrid_top1": 0, "hybrid_top3": 0}
results = []
for q, expected in questions:
    baseline = sorted(
        rows,
        key=lambda r: -(
            3 * len(terms(q) & terms(r["title"])) + len(terms(q) & terms(r["body"]))
        ),
    )
    result = call(action="compile", query=q, budget=320)
    ranking = [
        next(r["title"] for r in rows if r["revision"] == v["ref"])
        for v in result["ranking"]
    ]
    totals["lexical_top1"] += baseline[0]["title"] == expected
    totals["hybrid_top1"] += ranking[:1] == [expected]
    totals["hybrid_top3"] += expected in ranking[:3]
    results.append(
        dict(
            split="development" if len(results) < 12 else "additional",
            query=q,
            expected=expected,
            lexical=baseline[0]["title"],
            hybrid=ranking[:3],
        )
    )
print(json.dumps(dict(n=len(questions), **totals, results=results), indent=2))
