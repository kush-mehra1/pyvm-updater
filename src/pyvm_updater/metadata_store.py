from __future__ import annotations

import sqlite3
import threading
import time
from typing import Any

from ._scraping import fetch_python_downloads, parse_download_links, parse_release_schedule, parse_version_links
from .constants import MAX_RETRIES, METADATA_DB, METADATA_TTL_SECONDS, RETRY_DELAY


def _connect() -> sqlite3.Connection:
    METADATA_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(METADATA_DB))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS series (series TEXT PRIMARY KEY, status TEXT, first_release TEXT, end_of_support TEXT, latest_version TEXT, source TEXT, fetched_at INTEGER)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS versions (version TEXT PRIMARY KEY, url TEXT, source TEXT, fetched_at INTEGER)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    return conn


def _now() -> int:
    return int(time.time())


def is_cache_stale() -> bool:
    try:
        with _connect() as conn:
            cur = conn.execute("SELECT value FROM meta WHERE key='last_sync'")
            row = cur.fetchone()
            if not row:
                return True
            last_sync = int(row[0])
            return (_now() - last_sync) > METADATA_TTL_SECONDS
    except Exception:
        return True


def get_releases_from_cache() -> list[dict[str, Any]]:
    try:
        with _connect() as conn:
            cur = conn.execute(
                "SELECT series, status, first_release, end_of_support, latest_version FROM series ORDER BY series DESC"
            )
            rows = cur.fetchall()
            return [
                {
                    "series": r[0],
                    "status": r[1],
                    "first_release": r[2],
                    "end_of_support": r[3],
                    "latest_version": r[4],
                }
                for r in rows
            ]
    except Exception:
        return []


def get_versions_from_cache(limit: int = 50) -> list[dict[str, str]]:
    try:
        with _connect() as conn:
            cur = conn.execute("SELECT version, url FROM versions ORDER BY fetched_at DESC LIMIT ?", (limit,))
            rows = cur.fetchall()
            return [{"version": r[0], "url": r[1]} for r in rows]
    except Exception:
        return []


def sync_python_org() -> None:
    for attempt in range(MAX_RETRIES):
        try:
            soup = fetch_python_downloads()
            releases = parse_release_schedule(soup)
            series_versions = parse_version_links(soup)
            conn = _connect()
            for rel in releases:
                lv = series_versions.get(rel["series"])
                conn.execute(
                    "INSERT OR REPLACE INTO series(series, status, first_release, end_of_support, latest_version, source, fetched_at) VALUES(?,?,?,?,?,?,?)",
                    (
                        rel["series"],
                        rel["status"],
                        rel["first_release"],
                        rel["end_of_support"],
                        lv,
                        "python.org",
                        _now(),
                    ),
                )
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES('last_sync', ?)",
                (str(_now()),),
            )
            versions = parse_download_links(soup, limit=200)
            for v in versions:
                conn.execute(
                    "INSERT OR REPLACE INTO versions(version, url, source, fetched_at) VALUES(?,?,?,?)",
                    (v["version"], v["url"], "python.org", _now()),
                )
            conn.commit()
            return
        except Exception:
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))
            else:
                return


_sync_lock = threading.Lock()


def start_background_sync_if_stale() -> None:
    if not is_cache_stale():
        return
    if _sync_lock.locked():
        return

    def _run():
        try:
            _sync_lock.acquire()
            sync_python_org()
        finally:
            try:
                _sync_lock.release()
            except Exception:
                pass

    t = threading.Thread(target=_run, daemon=True)
    t.start()
