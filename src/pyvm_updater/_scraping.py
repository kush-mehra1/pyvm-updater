from __future__ import annotations

from typing import Any

import requests  # type: ignore
from bs4 import BeautifulSoup

from .constants import REQUEST_TIMEOUT
from .utils import validate_version_string

PYTHON_DOWNLOADS_URL = "https://www.python.org/downloads/"


def fetch_python_downloads() -> BeautifulSoup:
    resp = requests.get(PYTHON_DOWNLOADS_URL, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def parse_release_schedule(soup: BeautifulSoup) -> list[dict[str, Any]]:
    text = soup.get_text()
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    start_idx = None
    for i, line in enumerate(lines):
        if line == "Release schedule":
            start_idx = i + 1
            break
    releases: list[dict[str, Any]] = []
    if not start_idx:
        return releases
    i = start_idx
    while i < len(lines) - 5:
        line = lines[i]
        if validate_version_string(line) and line.count(".") == 1:
            series = line
            status = lines[i + 1] if i + 1 < len(lines) else ""
            first_release = lines[i + 3] if i + 3 < len(lines) else ""
            end_support = lines[i + 4] if i + 4 < len(lines) else ""
            if status and not status.startswith("Looking for"):
                releases.append(
                    {
                        "series": series,
                        "status": status,
                        "first_release": first_release,
                        "end_of_support": end_support,
                    }
                )
            i += 6
        else:
            i += 1
    return releases


def parse_version_links(soup: BeautifulSoup, limit: int | None = None) -> dict[str, str]:
    release_links = soup.find_all("span", class_="release-number")
    series_versions: dict[str, str] = {}
    items = release_links[:limit] if limit else release_links
    for release in items:
        link = release.find("a")
        if link:
            version_text = link.get_text(strip=True)
            if version_text.startswith("Python "):
                ver = version_text.replace("Python ", "")
                if validate_version_string(ver):
                    parts = ver.split(".")
                    if len(parts) >= 2:
                        series = f"{parts[0]}.{parts[1]}"
                        series_versions.setdefault(series, ver)
    return series_versions


def parse_download_links(soup: BeautifulSoup, limit: int = 50) -> list[dict[str, str]]:
    release_links = soup.find_all("span", class_="release-number")
    versions: list[dict[str, str]] = []
    for release in release_links[:limit]:
        link = release.find("a")
        if link:
            version_text = link.get_text(strip=True)
            if version_text.startswith("Python "):
                ver = version_text.replace("Python ", "")
                if validate_version_string(ver):
                    href_val = link.get("href")
                    if isinstance(href_val, str):
                        full = f"https://www.python.org{href_val}" if not href_val.startswith("http") else href_val
                    else:
                        full = ""
                    versions.append({"version": ver, "url": full})
    return versions
