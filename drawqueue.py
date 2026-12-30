"""DrawQueue: a local queue for public giveaway pages. No form submission."""

import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    score INTEGER NOT NULL CHECK(score BETWEEN 0 AND 100),
    state TEXT NOT NULL DEFAULT 'ready'
        CHECK(state IN ('ready','leased','reserved','review','skipped','confirmed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    lease TEXT UNIQUE,
    expires INTEGER,
    campaign TEXT UNIQUE,
    proof TEXT,
    reason TEXT
);
CREATE INDEX IF NOT EXISTS priority ON jobs(state,score DESC,id);
"""


def public_url(url):
    """Keep only simple public-looking page addresses. This is not a network allowlist."""
    if not re.fullmatch(r"https://[a-z0-9.-]+/[a-zA-Z0-9._~/-]{1,250}", url):
        raise ValueError("Use a public HTTPS page without query or fragment")
    host = urlsplit(url).hostname
    if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24}", host):
        raise ValueError("Invalid host")
    if host.split(".")[-1] in {"local", "lan", "internal", "localhost", "home", "arpa"}:
        raise ValueError("Local host")
    if ".." in url or re.search(r"confirm|reset|verify|token|password|/auth/", url, re.I):
        raise ValueError("Unsafe path")
    return url.rstrip("/")


class Queue:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.clock = clock
        with self.transaction() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def transaction(self):
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                yield con
        finally:
            con.close()

    def add(self, url, title, score=20):
        url = public_url(url)
        title = " ".join(title.split())
        if not 1 <= len(title) <= 120 or re.search(r"@|https?:|[<>]", title, re.I):
            raise ValueError("Use a short public title")
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("Score must be an integer from 0 to 100")
        with self.transaction() as con:
            return bool(con.execute(
                "INSERT INTO jobs(url,title,score) VALUES(?,?,?) ON CONFLICT(url) DO NOTHING",
                (url, title, score),
            ).rowcount)

    def _recover(self, con):
        con.execute("""
            UPDATE jobs SET state=CASE WHEN state='leased' AND attempts<3
                THEN 'ready' ELSE 'review' END,
                reason=CASE WHEN state='reserved' THEN 'uncertain' ELSE 'timeout' END,
                lease=NULL, expires=NULL WHERE expires<=?
        """, (int(self.clock()),))

    def claim(self, limit=5):
        if not 1 <= limit <= 5:
            raise ValueError("Claim one to five jobs")
        with self.transaction() as con:
            self._recover(con)
            items = []
            for index in range(limit):
                order = "random()" if index == 4 else "score DESC,id"
                job = con.execute(
                    "SELECT id,url,title,score FROM jobs WHERE state='ready' ORDER BY "
                    + order + " LIMIT 1"
                ).fetchone()
                if not job:
                    break
                lease = secrets.token_hex(16)
                expires = int(self.clock()) + 900
                con.execute("""
                    UPDATE jobs SET state='leased', attempts=attempts+1, lease=?,
                        expires=?, reason=NULL WHERE id=?
                """, (lease, expires, job["id"]))
                items.append(dict(job, lease=lease, expires=expires))
            return items

    def reserve(self, lease, campaign):
        if not re.fullmatch(r"[a-z0-9][a-z0-9._:-]{2,119}", campaign):
            raise ValueError("Use a stable lowercase organizer:campaign:edition key")
        with self.transaction() as con:
            self._recover(con)
            try:
                return bool(con.execute("""
                    UPDATE jobs SET state='reserved', campaign=?, expires=?
                    WHERE lease=? AND state='leased'
                """, (campaign, int(self.clock()) + 1800, lease)).rowcount)
            except sqlite3.IntegrityError:
                con.execute("""
                    UPDATE jobs SET state='skipped',reason='duplicate',lease=NULL,expires=NULL
                    WHERE lease=? AND state='leased'
                """, (lease,))
                return False

    def finish(self, lease, outcome):
        proof = outcome in ("success_screen", "confirmation_email")
        if not proof and outcome not in ("skip", "review"):
            raise ValueError("Unknown outcome")
        with self.transaction() as con:
            self._recover(con)
            row = con.execute("SELECT state FROM jobs WHERE lease=?", (lease,)).fetchone()
            if not row or (proof and row["state"] != "reserved"):
                return False
            state = "confirmed" if proof else "review"
            if outcome == "skip" and row["state"] == "leased":
                state = "skipped"
            con.execute("""
                UPDATE jobs SET state=?,proof=?,reason=?,lease=NULL,expires=NULL WHERE lease=?
            """, (state, outcome if proof else None, None if proof else outcome, lease))
            return True

    def status(self):
        with self.transaction() as con:
            self._recover(con)
            return dict(con.execute("SELECT state,count(*) FROM jobs GROUP BY state"))

    def review(self):
        with self.transaction() as con:
            self._recover(con)
            return [dict(row) for row in con.execute(
                "SELECT id,url,title,campaign,reason FROM jobs WHERE state='review' ORDER BY id"
            )]


if __name__ == "__main__":
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        queue = Queue(Path(tmp) / "demo.db")
        queue.add("https://example.org/draw", "Studio headphones", 90)
        queue.add("https://example.org/second", "Game bundle", 60)
        first, second = queue.claim()
        print("Claimed:", first["title"], "and", second["title"])
        reserved = queue.reserve(first["lease"], "example:headphones:01")
        if reserved:
            queue.finish(first["lease"], "success_screen")
        queue.finish(second["lease"], "review")
        print("Simulated results:", queue.status())
