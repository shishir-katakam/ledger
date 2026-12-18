from unittest.mock import patch
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DB_PATH=tmp.name + "/unit.db",
    ALLOW_DEMO="1",
    SECURE_COOKIE="0",
    PUBLIC_ORIGIN="",
    METRICS_KEY=secrets.token_hex(24),
)
import app as service
import platform_api as base
from app import app


def post(c, action, **kwargs):
    return c.post("/api", json=dict(action=action, **kwargs))


def good(c, action, **kwargs):
    r = post(c, action, **kwargs)
    assert r.status_code == 200, (r.status_code, r.text[:140])
    return r.json()


def client(guest=True):
    c = TestClient(app)
    r = c.post(
        "/auth",
        json={"guest": True} if guest else {"name": "tester", "password": password},
    )
    assert r.status_code == 200, r.text
    return c


password = secrets.token_hex(16)
base.provision("tester", password)


class Common(unittest.TestCase):
    def setUp(self):
        base.buckets.clear()

    def test_private_cache_and_asset_revalidation(self):
        c = client()
        self.assertEqual(c.get("/session").headers["cache-control"], "no-store")
        self.assertEqual(post(c, "list").headers["cache-control"], "no-store")
        res = c.get("/static/client.js")
        self.assertEqual(res.headers["cache-control"], "public, no-cache")
        self.assertEqual(
            c.get(
                "/static/client.js", headers={"If-None-Match": res.headers["etag"]}
            ).status_code,
            304,
        )

    def test_disabling_demo_revokes_guest_access(self):
        c = client()
        with patch.object(base, "demo", False):
            self.assertEqual(post(c, "list").status_code, 401)
            self.assertEqual(c.post("/auth", json={"guest": True}).status_code, 403)
            self.assertEqual(post(client(False), "list").status_code, 200)

    def test_successful_auth_clears_account_strikes(self):
        for _ in range(7):
            base.limited(("login", "tester"), 8)
        c = client(False)
        self.assertNotIn(("login", "tester"), base.buckets)
        self.assertIn(("auth", "testclient"), base.buckets)
        self.assertEqual(c.post("/auth", json={"guest": "false"}).status_code, 422)

    def test_password_change_revokes_all_sessions(self):
        name = "private_" + secrets.token_hex(6)
        base.provision(name, password)
        users = [TestClient(app), TestClient(app)]
        for c in users:
            self.assertEqual(
                c.post("/auth", json=dict(name=name, password=password)).status_code,
                200,
            )
        base.provision(name, secrets.token_hex(21), reset=True)
        for c in users:
            self.assertEqual(post(c, "list").status_code, 401)

    def test_readiness(self):
        c = TestClient(app)
        self.assertTrue(c.get("/health").json()["ready"])
        self.assertIn("frame-ancestors", c.get("/").headers["content-security-policy"])

    def test_login_and_logout(self):
        c = client(False)
        self.assertTrue(c.get("/session").json()["account"])
        self.assertEqual(post(c, "list").status_code, 200)
        c.post("/logout", json={})
        self.assertEqual(post(c, "list").status_code, 401)

    def test_password_not_logged_in_validation(self):
        c = TestClient(app)
        self.assertNotIn(
            password, c.post("/auth", json={"password": password * 12}).text
        )
        self.assertEqual(
            c.post("/auth", json={"name": "tester", "password": "bad"}).status_code, 401
        )

    def test_abuse_throttle(self):
        c = TestClient(app)
        for i in range(8):
            base.limited(("login", "tester"), 8)
        self.assertEqual(
            c.post("/auth", json={"name": "tester", "password": "bad"}).status_code, 429
        )

    def test_origin(self):
        self.assertEqual(
            client()
            .post(
                "/api",
                json={"action": "list"},
                headers={"Origin": "https://other.test"},
            )
            .status_code,
            403,
        )

    def test_invalid_payload(self):
        c = client()
        self.assertEqual(post(c, "list", extra=1).status_code, 422)
        self.assertEqual(c.post("/api", json={"x": "q" * 1800000}).status_code, 413)

    def test_session_expiry(self):
        c = client()
        with base.db(True) as db:
            db.execute(
                "update sessions set expires=0 where hash=?",
                (base.digest(c.cookies[base.cookie]),),
            )
        self.assertEqual(post(c, "list").status_code, 401)

    def test_metrics(self):
        c = TestClient(app)
        self.assertEqual(c.get("/metrics").status_code, 403)
        self.assertEqual(
            c.get(
                "/metrics",
                headers={"authorization": "Bearer " + os.environ["METRICS_KEY"]},
            ).status_code,
            200,
        )

    def test_guest_delete(self):
        c = client()
        owner = c.get("/session").json()["account"]["id"]
        c.post("/logout", json={})
        with base.db() as db:
            self.assertIsNone(
                db.execute("select id from accounts where id=?", (owner,)).fetchone()
            )

    def test_backup_restore(self):
        dest = tmp.name + "/backup.db"
        subprocess.run([sys.executable, "manage.py", "backup", dest], check=True)
        from contextlib import closing

        with closing(sqlite3.connect(dest)) as c:
            self.assertEqual(c.execute("pragma integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                c.execute("select count(*) from sessions").fetchone()[0], 0
            )
            self.assertEqual(
                c.execute(
                    'select count(*) from accounts where name="tester"'
                ).fetchone()[0],
                1,
            )
        subprocess.run(
            [
                sys.executable,
                "-c",
                'from platform_api import resolve,db; from app import app; from fastapi.testclient import TestClient; import os; c=TestClient(app); assert c.post("/auth",json={"name":"tester","password":os.environ["RESTORE_PASSWORD"]}).status_code==200; assert c.post("/api",json={"action":"list"}).status_code==200',
            ],
            env=dict(os.environ, DB_PATH=dest, RESTORE_PASSWORD=password),
            check=True,
        )


class Domain(unittest.TestCase):
    def setUp(self):
        base.buckets.clear()
        self.c = client()

    def fact(self, body="Use independent queues", ref=""):
        return dict(title="Jobs", body=body, source="Design review", previous=ref)

    def test_history(self):
        a = good(self.c, "write", facts=[self.fact()])["rows"][0]
        b = good(
            self.c, "write", facts=[self.fact("Delegate to workers", a["revision"])]
        )
        self.assertEqual(
            good(self.c, "list", at=a["seq"])["rows"][0]["body"], a["body"]
        )
        self.assertNotIn(a["body"], good(self.c, "compile", budget=8192)["brief"])
        self.assertEqual(post(self.c, "forget", ref=a["revision"]).status_code, 409)
        self.assertEqual(len(good(self.c, "history", ref=a["revision"])["versions"]), 2)
        good(self.c, "forget", ref=b["rows"][0]["revision"])
        self.assertEqual(post(self.c, "history", ref=a["revision"]).status_code, 404)

    def test_stale_batch(self):
        good(self.c, "write", facts=[self.fact()])
        r = post(
            self.c,
            "write",
            facts=[
                dict(self.fact(), title="New entry"),
                dict(self.fact(), title=" JOBS "),
            ],
        )
        self.assertEqual(r.status_code, 409)
        self.assertNotIn("New entry", str(good(self.c, "list")))

    def test_token_budget(self):
        for n in (32, 64, 125, 2048):
            d = good(self.c, "compile", budget=n)
            self.assertLessEqual(service.tokenize(d["brief"]), n)
            for line in d["brief"].splitlines():
                self.assertIn("revision", json.loads(line))

    def test_retrieval(self):
        d = good(self.c, "compile", query="How much does it cost to subscribe?")
        self.assertIn("Pricing", d["brief"])

    def test_concurrent_updates(self):
        a = good(self.c, "write", facts=[self.fact()])["rows"][0]
        with ThreadPoolExecutor(3) as p:
            r = sorted(
                p.map(
                    lambda i: post(
                        self.c, "write", facts=[self.fact(str(i), a["revision"])]
                    ).status_code,
                    range(3),
                )
            )
        self.assertEqual(r, [200, 409, 409])

    def test_isolation(self):
        a = good(self.c, "write", facts=[self.fact()])["rows"][0]
        self.assertEqual(post(client(), "history", ref=a["revision"]).status_code, 404)
        self.assertEqual(good(self.c, "list", space="Other")["rows"], [])

    def test_proposals(self):
        r = good(
            self.c,
            "extract",
            source="Memo",
            notes="Jobs: Async\nUse S3 for files\nWhat now?\nPricing is now free",
        )
        self.assertEqual(len(r["proposals"]), 3)
        self.assertTrue(r["proposals"][-1]["previous"])
        self.assertEqual(len(good(self.c, "list")["rows"]), 8)

    def test_snapshot_read_only(self):
        self.assertEqual(
            post(self.c, "write", at=2, facts=[self.fact()]).status_code, 422
        )

    def test_absent_topic(self):
        self.assertEqual(
            good(self.c, "compile", query="weather forecast for Chicago")["brief"], ""
        )

    def test_skipped_item_does_not_block_smaller_one(self):
        f1 = self.fact("Queue jobs.")
        f2 = dict(self.fact("Long explanation. " * 60), title="Report")
        good(self.c, "write", space="Budget", facts=[f1, f2])
        j = good(self.c, "compile", space="Budget", budget=80)
        self.assertIn("Queue jobs.", j["brief"])
        self.assertEqual([r["included"] for r in j["ranking"]], [False, True])

    def test_search_does_not_pack_token_output(self):
        from unittest.mock import patch

        with patch(
            "app.tokenize", side_effect=AssertionError("unnecessary tokenization")
        ):
            result = good(self.c, "search", query="Pricing")
        self.assertIn("ranking", result)
        self.assertNotIn("brief", result)

    def test_compile_skips_history_scan(self):
        from unittest.mock import patch

        events = []
        original = base.sqlite3.connect

        def trace(*args, **kwargs):
            conn = original(*args, **kwargs)
            conn.set_trace_callback(events.append)
            return conn

        with patch("platform_api.sqlite3.connect", side_effect=trace):
            good(self.c, "compile", query="pricing")
        self.assertFalse(any("select seq,created,title" in s.lower() for s in events))

    def test_exact_packing_boundaries(self):
        import json
        from app import tokenize

        facts = [
            dict(title=f"key{k}", body=v, source="Source " + str(k))
            for k, v in enumerate(
                [
                    "అవును",
                    "नमस्ते",
                    "a" * 1400,
                    "★" * 30,
                    "<|endoftext|>",
                    "a\nb ",
                    "東京",
                    "🙂🙂🙂",
                    "“quoted”",
                    "two",
                ]
            )
        ]
        result = good(self.c, "write", space="Tokens", facts=facts)
        for budget in (32, 40, 60, 80, 99, 120, 179, 221, 348, 520, 8192):
            lines = []
            for row in result["rows"]:
                line = json.dumps(
                    dict(
                        topic=row["title"],
                        decision=row["body"],
                        source=row["source"],
                        revision=row["revision"],
                    ),
                    separators=(",", ":"),
                    ensure_ascii=False,
                )
                if tokenize("\n".join(lines + [line])) <= budget:
                    lines.append(line)
            got = good(self.c, "compile", space="Tokens", budget=budget)
            self.assertEqual(got["brief"], "\n".join(lines))
            self.assertEqual(got["used"], tokenize(got["brief"]))

    def test_empty_update_batch_rejected_before_inference(self):
        from unittest.mock import patch

        with patch("app.vectors", side_effect=AssertionError("unnecessary inference")):
            self.assertEqual(post(self.c, "write", facts=[]).status_code, 422)

    def test_future_revisions_excluded_from_snapshot_history_search_and_context(self):
        old = good(self.c, "write", facts=[self.fact("Jobs use amber queue")])["rows"][
            0
        ]
        new = good(
            self.c, "write", facts=[self.fact("Jobs use blue queue", old["revision"])]
        )["rows"][0]
        h = good(self.c, "history", at=old["seq"], ref=old["revision"])
        self.assertEqual([i["revision"] for i in h["versions"]], [old["revision"]])
        for action in ("search", "compile"):
            response = good(self.c, action, at=old["seq"], query="Jobs", budget=8192)
            self.assertNotIn(new["revision"], str(response))
            self.assertIn(old["revision"], str(response))

    def test_review_verifies_bytes_revisions_sources_and_budget(self):
        from verify_context import verify

        result = good(self.c, "compile", budget=8192)
        payload = result.pop("brief").encode("utf-8")
        self.assertEqual(verify(payload, result), (8, result["used"]))
        with self.assertRaises(ValueError):
            verify(payload + b" ", result)
        with self.assertRaises(ValueError):
            verify(payload, dict(result, used=1))
        with self.assertRaises(ValueError):
            verify(payload, dict(result, ranking=list(reversed(result["ranking"]))))
        result["ranking"][0]["source"] = "Changed"
        with self.assertRaises(ValueError):
            verify(payload, result)

    def test_comparison_is_owner_and_project_scoped(self):
        t = good(self.c, "list")["timeline"][-1]["seq"]
        result = good(self.c, "compare", at=t)
        self.assertEqual(
            (result["added"], result["revised"], result["unchanged"]), (7, 1, 0)
        )
        revised = next(row for row in result["changes"] if row["before"])
        self.assertIn("Singapore", revised["before"]["body"])
        self.assertIn("Mumbai", revised["after"]["body"])
        self.assertEqual(post(client(), "compare", at=t).status_code, 404)
        self.assertEqual(post(self.c, "compare", at=t, space="Other").status_code, 404)
        current = good(self.c, "compare", at=result["through"])
        self.assertEqual(current["changes"], [])

    def test_forgotten_entries_never_reappear_in_comparison(self):
        base_seq = good(self.c, "list")["timeline"][0]["seq"]
        r = good(self.c, "write", facts=[self.fact("Discard this entry")])["rows"][0]
        good(self.c, "forget", ref=r["revision"])
        self.assertEqual(good(self.c, "compare", at=base_seq)["changes"], [])
        self.assertEqual(post(self.c, "compare", at=r["seq"]).status_code, 404)
