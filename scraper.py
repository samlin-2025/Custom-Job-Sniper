"""
scraper.py
Fallback fetcher for companies not on Greenhouse/Lever.
Supports two strategies:
  - "requests"   : fast, for static HTML pages
  - "playwright" : headless Chromium, for JS-rendered pages (Workday, etc.)

Returns same normalized schema as greenhouse.py:
    [{"id": str, "title": str, "location": str, "url": str}, ...]

ID is a deterministic hash of (title + url) since these pages
don't expose numeric IDs — stable across runs as long as the
job posting itself doesn't change.
"""

import hashlib
import re
import time

import requests
from bs4 import BeautifulSoup

TIMEOUT = 15
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _make_id(title: str, url: str) -> str:
    """Stable ID from title + URL so we can diff across runs."""
    raw = f"{title.lower().strip()}|{url.strip()}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _normalize(title: str, url: str, location: str = "") -> dict:
    return {
        "id":       _make_id(title, url),
        "title":    title.strip(),
        "location": location.strip(),
        "url":      url.strip(),
    }


# ─────────────────────────────────────────────────────────────
# Strategy A: requests + BeautifulSoup (static pages)
# ─────────────────────────────────────────────────────────────

def fetch_static(url: str, parser_fn) -> list[dict]:
    """
    GET the page with requests, parse with a custom parser_fn.
    parser_fn(soup: BeautifulSoup) -> list[dict]
    """
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    return parser_fn(soup)


# ─────────────────────────────────────────────────────────────
# Strategy B: Playwright (JS-rendered pages)
# ─────────────────────────────────────────────────────────────

def fetch_playwright(url: str, parser_fn, wait_selector: str = None) -> list[dict]:
    """
    Launches headless Chromium, waits for JS to render, then parses.
    parser_fn(html: str) -> list[dict]
    wait_selector: CSS selector to wait for before parsing (optional)
    """
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(extra_http_headers=HEADERS)
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)

        if wait_selector:
            try:
                page.wait_for_selector(wait_selector, timeout=10_000)
            except PWTimeout:
                pass  # proceed anyway, page may have loaded differently

        # Extra wait for lazy-rendered job lists
        time.sleep(2)
        html = page.content()
        browser.close()

    return parser_fn(html)


# ─────────────────────────────────────────────────────────────
# Per-company parsers
# ─────────────────────────────────────────────────────────────

def _parse_workday(html: str) -> list[dict]:
    """
    Workday pages (Ambarella, Apple, etc.) render job cards with
    data-automation-id="jobTitle" on the anchor tag.
    """
    soup = BeautifulSoup(html, "html.parser")
    jobs = []

    # Primary selector: Workday's standard job title links
    for a in soup.find_all("a", {"data-automation-id": "jobTitle"}):
        title = a.get_text(strip=True)
        href  = a.get("href", "")
        if not title:
            continue
        # Location is usually in a sibling dd with data-automation-id="locations"
        location = ""
        parent = a.find_parent("li") or a.find_parent("div")
        if parent:
            loc_el = parent.find(attrs={"data-automation-id": "locations"})
            if loc_el:
                location = loc_el.get_text(strip=True)
        jobs.append(_normalize(title, href, location))

    return jobs


def _parse_generic(html: str, base_url: str = "") -> list[dict]:
    """
    Generic fallback: grab all <a> tags that look like job postings.
    Heuristic: links containing /job/ /jobs/ /careers/ /opening/ in href.
    """
    soup = BeautifulSoup(html, "html.parser")
    jobs = []
    seen = set()
    job_path_re = re.compile(r"/(job|jobs|careers|opening|position|role)/", re.I)

    for a in soup.find_all("a", href=True):
        href  = a["href"]
        title = a.get_text(strip=True)
        if not title or len(title) < 4:
            continue
        if not job_path_re.search(href):
            continue
        # Make absolute URL
        if href.startswith("/"):
            href = base_url.rstrip("/") + href
        key = (title.lower(), href)
        if key in seen:
            continue
        seen.add(key)
        jobs.append(_normalize(title, href))

    return jobs


# ─────────────────────────────────────────────────────────────
# Public fetch interface (mirrors greenhouse.fetch signature)
# ─────────────────────────────────────────────────────────────

def fetch(company_cfg: dict) -> list[dict]:
    """
    Main entry. company_cfg comes from config.yaml for an ats: workday/custom entry.
    Selects the right strategy and parser automatically.
    """
    ats = company_cfg.get("ats", "custom")
    url = company_cfg.get("url", "")

    if ats == "workday":
        return fetch_playwright(url, _parse_workday, wait_selector="[data-automation-id='jobTitle']")
    else:
        # Generic custom page — try static first, fall back to playwright
        try:
            base = "/".join(url.split("/")[:3])
            return fetch_static(url, lambda soup: _parse_generic(str(soup), base))
        except Exception:
            base = "/".join(url.split("/")[:3])
            return fetch_playwright(url, lambda html: _parse_generic(html, base))


# ─────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    from unittest.mock import patch, MagicMock

    # ── Test 1: _make_id is stable and unique ─────────────────
    id1 = _make_id("RTL Intern", "https://example.com/job/1")
    id2 = _make_id("RTL Intern", "https://example.com/job/1")
    id3 = _make_id("CUDA Intern", "https://example.com/job/2")
    assert id1 == id2, "Same input must produce same ID"
    assert id1 != id3, "Different input must produce different ID"
    assert len(id1) == 16
    print("  ✅  Test 1 passed: _make_id stable and unique")

    # ── Test 2: _parse_workday parses job cards ───────────────
    workday_html = """
    <html><body>
      <ul>
        <li>
          <a data-automation-id="jobTitle" href="/job/rtl-intern">RTL Design Intern</a>
          <dd data-automation-id="locations">Austin, TX</dd>
        </li>
        <li>
          <a data-automation-id="jobTitle" href="/job/cuda-intern">CUDA Kernel Intern</a>
          <dd data-automation-id="locations">Remote</dd>
        </li>
        <li>
          <a data-automation-id="jobTitle" href="/job/senior-asic">Senior ASIC Engineer</a>
          <dd data-automation-id="locations">San Jose, CA</dd>
        </li>
      </ul>
    </body></html>
    """
    jobs = _parse_workday(workday_html)
    assert len(jobs) == 3
    assert jobs[0]["title"] == "RTL Design Intern"
    assert jobs[0]["location"] == "Austin, TX"
    assert jobs[1]["title"] == "CUDA Kernel Intern"
    assert jobs[1]["location"] == "Remote"
    # IDs must be deterministic strings
    assert len(jobs[0]["id"]) == 16
    print("  ✅  Test 2 passed: _parse_workday extracts jobs + locations")

    # ── Test 3: _parse_generic catches /jobs/ links ───────────
    generic_html = """
    <html><body>
      <a href="/jobs/hardware-intern">Hardware Intern</a>
      <a href="/jobs/ml-engineer">ML Engineer</a>
      <a href="/about">About Us</a>
      <a href="/blog/post-1">Blog Post</a>
    </body></html>
    """
    jobs2 = _parse_generic(generic_html, "https://example.com")
    assert len(jobs2) == 2
    assert jobs2[0]["title"] == "Hardware Intern"
    assert jobs2[0]["url"] == "https://example.com/jobs/hardware-intern"
    print("  ✅  Test 3 passed: _parse_generic filters job links correctly")

    # ── Test 4: _parse_generic deduplicates ───────────────────
    dupe_html = """
    <html><body>
      <a href="/jobs/intern">Software Intern</a>
      <a href="/jobs/intern">Software Intern</a>
    </body></html>
    """
    jobs3 = _parse_generic(dupe_html, "https://example.com")
    assert len(jobs3) == 1, f"Expected 1, got {len(jobs3)}"
    print("  ✅  Test 4 passed: _parse_generic deduplicates")

    # ── Test 5: fetch_static calls requests and parser ────────
    mock_resp = MagicMock()
    mock_resp.text = generic_html
    mock_resp.raise_for_status = MagicMock()
    with patch("requests.get", return_value=mock_resp):
        result = fetch_static("https://example.com/careers",
                              lambda soup: _parse_generic(str(soup), "https://example.com"))
    assert len(result) == 2
    print("  ✅  Test 5 passed: fetch_static wires requests → parser")

    # ── Test 6: empty page returns [] without crashing ────────
    jobs4 = _parse_workday("<html><body><p>No openings right now.</p></body></html>")
    assert jobs4 == []
    jobs5 = _parse_generic("<html><body></body></html>", "https://example.com")
    assert jobs5 == []
    print("  ✅  Test 6 passed: empty pages return [] gracefully")

    # ── Test 7: IDs are consistent with differ.py expectations ─
    # differ.py stores IDs as strings — verify scraper outputs strings
    assert isinstance(jobs[0]["id"], str)
    assert isinstance(jobs[0]["title"], str)
    assert isinstance(jobs[0]["location"], str)
    assert isinstance(jobs[0]["url"], str)
    print("  ✅  Test 7 passed: output schema matches differ.py contract")

    print()
    print("PASS — all 7 tests passed")
