"""Versioned project memory. All writes are optimistic and atomic."""

import hashlib
import json
import re
import secrets

import time
import unicodedata
from typing import Literal

import numpy as np
from fastapi import Depends
from platform_api import Data, app, check, db, user, demo
from pydantic import Field
from semantic import embed

from verify_context import tokenize


def canonical(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


STOPWORDS = frozenset(
    "the a in are do we is to and for of did at what on how our with when should which were was".split()
)


def terms(s):
    return set(re.findall(r"\w+", canonical(s))) - STOPWORDS


with db() as c:
    c.executescript("""
create table if not exists memories(
 seq integer primary key autoincrement,owner integer not null references accounts on delete cascade,
 space text not null,topic text not null,title text not null,body text not null,source text not null,
 category text not null,created integer not null,vec blob not null, revision text not null unique);
create index if not exists timeline_by_project on memories(owner,space,seq desc);
create index if not exists memory_versions on memories(owner,space,topic,seq desc);
""")


class Fact(Data):
    title: str = Field(min_length=1, max_length=70)
    body: str = Field(min_length=1, max_length=1400)
    source: str = Field(min_length=1, max_length=170)
    category: Literal["Product", "Engineering", "Design", "Operations", "Personal"] = (
        "Product"
    )
    previous: str = Field("", max_length=40)


class Input(Data):
    action: Literal[
        "list", "write", "forget", "compile", "extract", "history", "search", "compare"
    ]
    space: str = Field("Atlas", pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,31}$")
    facts: list[Fact] = Field(default_factory=list, max_length=12)
    query: str = Field("", max_length=400)
    notes: str = Field("", max_length=9000)
    source: str = Field("", max_length=170)
    at: int = Field(0, ge=0, le=2**60)
    budget: int = Field(320, ge=32, le=8192)
    ref: str = Field("", max_length=40)
    category: str = Field("", max_length=32)


def insert(c, uid, space, facts, vecs, start=None):
    check(facts, "Add at least one memory.")
    check(
        c.execute("select count(*) from memories where owner=?", (uid,)).fetchone()[0]
        + len(facts)
        <= 5000,
        "Account history limit reached. Export or forget old topics.",
    )
    count = c.execute(
        "select count(distinct topic) from memories where owner=? and space=?",
        (uid, space),
    ).fetchone()[0]
    for i, (f, v) in enumerate(zip(facts, vecs, strict=True)):
        key = canonical(f.title)
        check(
            key and f.body.strip() and f.source.strip(),
            "A title, decision and source are required.",
        )
        prev = c.execute(
            "select revision from memories where owner=? and space=? and topic=? order by seq desc limit 1",
            (uid, space, key),
        ).fetchone()
        check(
            (prev[0] if prev else "") == f.previous,
            "This topic already exists or changed. Reload and review its latest version.",
            409,
        )
        if not prev:
            count += 1
        check(count <= 300, "A project holds up to 300 active memories.")
        c.execute(
            "insert into memories(owner,space,topic,title,body,source,category,created,vec,revision) values(?,?,?,?,?,?,?,?,?,?)",
            (
                uid,
                space,
                key,
                f.title.strip(),
                f.body.strip(),
                f.source.strip(),
                f.category,
                (start + i * 86400000 if start else time.time_ns() // 1000000),
                v.tobytes(),
                secrets.token_hex(12),
            ),
        )


def vectors(facts):
    return embed([f.title + ". " + f.body for f in facts])


examples = [
    (
        "Launch region",
        "The first beta will run in Singapore.",
        "Kickoff notes",
        "Operations",
    ),
    (
        "Visual system",
        "Use warm ivory surfaces, forest green accents and a serif display face.",
        "Design review",
        "Design",
    ),
    (
        "Beta access",
        "Invite 80 independent designers to test the collaborative canvas before opening the public waitlist.",
        "Research plan",
        "Product",
    ),
    (
        "Storage",
        "Keep project files in object storage. Save metadata and version history in PostgreSQL.",
        "ADR 014",
        "Engineering",
    ),
    (
        "Authentication",
        "Use passwordless email links for the beta. Invites expire after 24 hours.",
        "ADR 016",
        "Engineering",
    ),
    (
        "Pricing",
        "Keep the beta free. Test a monthly plan after the first 80 active teams.",
        "Founder sync",
        "Product",
    ),
    (
        "Retention",
        "Remove inactive beta workspaces after 90 days and provide an export first.",
        "Privacy review",
        "Operations",
    ),
    (
        "Mobile layout",
        "Place canvas controls in a bottom sheet. Match the desktop visual system.",
        "Prototype critique",
        "Design",
    ),
    (
        "Launch region",
        "Host the private beta in Mumbai to reduce latency for our first teams in India.",
        "Infrastructure review",
        "Operations",
    ),
]
seed_facts = [Fact(title=t, body=b, source=s, category=k) for t, b, s, k in examples]
seed_vectors = vectors(seed_facts) if demo else None


def seed(c, uid):
    start = int(time.time() * 1000) - 9 * 86400000
    insert(c, uid, "Atlas", seed_facts[:-1], seed_vectors[:-1], start)
    ref = c.execute(
        "select revision from memories where owner=? order by seq limit 1", (uid,)
    ).fetchone()[0]
    insert(
        c,
        uid,
        "Atlas",
        [seed_facts[-1].model_copy(update={"previous": ref})],
        seed_vectors[-1:],
        start + 8 * 86400000,
    )


app.state.seed = seed


def current(c, uid, x):
    return c.execute(
        """select m.*, n.versions from memories m join
    (select max(seq) as latest,count(*) as versions from memories where owner=? and space=? and seq<=? group by topic) n on m.seq=n.latest order by seq desc""",
        (uid, x.space, x.at or 2**62),
    ).fetchall()


def public(r):
    return {k: r[k] for k in r.keys() if k not in ("vec", "owner", "topic")}


def extract(notes, source, rows):
    check(source.strip() and notes.strip(), "Paste notes and a source first.")
    proposals = []
    for part in notes.splitlines():
        s = re.sub(
            r"^\s*(?:[-*•]|\d+[.)])?\s*(?:decision:\s*)?", "", part, flags=re.I
        ).strip()
        if not s or s.endswith("?"):
            continue
        m = re.fullmatch(
            r"(.{1,70}?)(?:\s*[:=]\s*|\s+(?:will be|is now|is|should be|->|→)\s+)(.{1,1400})",
            s,
            re.I,
        )
        if m:
            title, body = m.groups()
        else:
            m = re.fullmatch(
                r"(?:we (?:chose|will use|decided to use)|use) (.{1,800}?) for (.{1,70})[.]?",
                s,
                re.I,
            )
            if not m:
                continue
            body, title = m.groups()
        if not canonical(title) or not body.strip():
            continue
        prev = next((r for r in rows if r["topic"] == canonical(title)), None)
        proposals.append(
            dict(
                title=title.strip(),
                body=body.strip(),
                source=source.strip(),
                category=prev["category"] if prev else "Product",
                previous=prev["revision"] if prev else "",
                before=prev["body"] if prev else "",
            )
        )
        check(len(proposals) <= 12, "Split these notes into batches of 12 decisions.")
    check(
        proposals,
        "Use one decision per line, e.g. “Hosting: Mumbai” or “Use Redis for caching”.",
    )
    return proposals


def compile_brief(rows, x):
    items = [r for r in rows if not x.category or x.category == r["category"]]
    query = x.query.strip()
    q = embed([query])[0] if query and items else None
    qt = terms(query)
    scored = []
    cosines = []
    for r in items:
        cosine = float(np.frombuffer(r["vec"], dtype=np.float32) @ q) if query else 0
        cosines.append(cosine)
        overlap = (
            qt & terms(r["title"] + " " + r["body"] + " " + r["source"])
            if qt
            else set()
        )
        # A soft threshold admits a single weaker match only when it
        # clearly separates from the nearest alternative.
        if query and not overlap and cosine < 0.24:
            continue
        lexical = (
            (len(overlap) + len(qt & terms(r["title"]))) / (len(qt) * 2) if qt else 0
        )
        score = 0.67 * cosine + 0.33 * lexical
        scored.append((score, r, cosine, sorted(overlap)))
    scored.sort(key=lambda t: t[0], reverse=True)
    if query:
        second = (sorted(cosines, reverse=True) + [0.0, 0.0])[1]
        scored = [
            r
            for i, r in enumerate(scored)
            if r[3] or r[2] >= 0.29 or (i == 0 and r[2] - second >= 0.06)
        ]
    why = [
        dict(
            ref=r["revision"],
            similarity=round(cos, 3),
            matched=matched,
            score=round(score, 3),
        )
        for score, r, cos, matched in scored
    ]
    if x.action == "search":
        return dict(ranking=why)
    # Each serialized line ends with a hexadecimal ID and a fixed JSON suffix.
    # cl100k_base splits on the newline before the next opening brace. Count
    # finished lines once, then verify the complete text at the boundary.
    lines = []
    prefix_cost = 0
    for i, (_, r, _, _) in enumerate(scored):
        line = json.dumps(
            dict(
                topic=r["title"],
                decision=r["body"],
                source=r["source"],
                revision=r["revision"],
            ),
            separators=(",", ":"),
            ensure_ascii=False,
        )
        cost = tokenize(line)
        why[i].update(tokens=cost, title=r["title"], source=r["source"], seq=r["seq"])
        fits = prefix_cost + cost <= x.budget
        why[i]["included"] = fits
        if fits:
            lines.append(line)
            prefix_cost += tokenize(line + "\n")
    brief = "\n".join(lines)
    used = tokenize(brief)
    check(used <= x.budget, "Token accounting mismatch. Context was not returned.", 500)
    return dict(
        brief=brief,
        used=used,
        ranking=why,
        sha256=hashlib.sha256(brief.encode("utf-8")).hexdigest(),
        space=x.space,
        at=x.at,
        category=x.category,
        budget=x.budget,
        encoding="cl100k_base",
        format="ledger.context.v1",
    )


def comparison(c, uid, x):
    # Read the historical and current views in a single SQLite read transaction.
    check(
        x.at > 0
        and c.execute(
            "select 1 from memories where owner=? and space=? and seq=?",
            (uid, x.space, x.at),
        ).fetchone(),
        "Select an available snapshot in this project.",
        404,
    )
    old = {r["topic"]: r for r in current(c, uid, x)}
    now = current(c, uid, x.model_copy(update={"at": 0}))
    changes = []
    added = revised = 0
    for row in now:
        previous = old.get(row["topic"])
        if previous is not None and previous["revision"] == row["revision"]:
            continue
        if previous is None:
            added += 1
        else:
            revised += 1
        changes.append(
            dict(
                before=public(previous) if previous is not None else None,
                after=public(row),
            )
        )
    return dict(
        space=x.space,
        at=x.at,
        through=now[0]["seq"],
        added=added,
        revised=revised,
        unchanged=len(now) - len(changes),
        changes=changes,
    )


@app.post("/api")
def api(x: Input, a=Depends(user)):
    uid = a["id"]
    check(x.space == x.space.strip(), "Remove spaces from project edges.")
    write = x.action in ("write", "forget")
    check(not (write and x.at), "Snapshots are read-only.")
    if x.action == "write":
        check(x.facts, "Add at least one memory.")
        keys = {canonical(f.title) for f in x.facts}
        check(
            len(keys) == len(x.facts),
            "A batch must contain only one decision per topic. Review duplicate titles.",
            409,
        )
        check(
            "" not in keys
            and all(f.source.strip() and f.body.strip() for f in x.facts),
            "Add a decision, title and source.",
        )
    if x.action == "compare":
        with db() as c:
            return comparison(c, uid, x)
    if x.action in ("compile", "search"):
        with db() as c:
            rows = current(c, uid, x)
        return compile_brief(rows, x)
    vs = vectors(x.facts) if x.action == "write" else None
    with db(write) as c:
        if x.action == "write":
            insert(c, uid, x.space, x.facts, vs)
        if x.action in ("forget", "history"):
            row = c.execute(
                "select topic from memories where owner=? and space=? and revision=?",
                (uid, x.space, x.ref),
            ).fetchone()
            check(row, "Memory no longer available.", 404)
            args = (uid, x.space, row[0])
            if x.action == "history":
                return {
                    "versions": [
                        public(r)
                        for r in c.execute(
                            "select * from memories where owner=? and space=? and topic=? and seq<=? order by seq desc",
                            (*args, x.at or 2**62),
                        )
                    ]
                }
            latest = c.execute(
                "select revision from memories where owner=? and space=? and topic=? order by seq desc limit 1",
                args,
            ).fetchone()[0]
            check(x.ref == latest, "Review the latest revision before deletion.", 409)
            c.execute(
                "delete from memories where owner=? and space=? and topic=?", args
            )
        rows = current(c, uid, x)
        if x.action == "extract":
            return {"proposals": extract(x.notes, x.source, rows)}
        projects = [
            r[0]
            for r in c.execute(
                "select distinct space from memories where owner=? order by space",
                (uid,),
            )
        ]
        timeline = [
            dict(r)
            for r in c.execute(
                "select seq,created,title from memories where owner=? and space=? order by seq desc",
                (uid, x.space),
            )
        ]
    # A sparse nearest-neighbour graph keeps weak links visible without a full clique.
    edges = []
    if len(rows) > 1:
        matrix = np.stack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows])
        sim = matrix @ matrix.T
        for i in range(1, len(rows)):
            j = int(np.argmax(sim[i, :i]))
            edges.append([i, j, round(float(sim[i, j]), 3)])
    return dict(
        space=x.space,
        projects=projects,
        rows=[public(r) for r in rows],
        timeline=timeline,
        edges=edges,
    )
