"""
greenhouse.py
Fetches job listings from the Greenhouse public JSON API.
No auth required. Returns a normalized list of job dicts.
"""

import requests

GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
TIMEOUT = 10  # seconds


def fetch(slug: str) -> list[dict]:
    """
    Fetch all jobs for a Greenhouse board slug.

    Returns list of:
        {
            "id":       str,
            "title":    str,
            "location": str,
            "url":      str,
        }
    Raises requests.RequestException on network error.
    """
    url = GREENHOUSE_API.format(slug=slug)
    resp = requests.get(url, timeout=TIMEOUT)
    resp.raise_for_status()

    data = resp.json()
    jobs = data.get("jobs", [])

    normalized = []
    for job in jobs:
        normalized.append({
            "id":       str(job.get("id", "")),
            "title":    job.get("title", "").strip(),
            "location": _extract_location(job),
            "url":      job.get("absolute_url", ""),
        })
    return normalized


def _extract_location(job: dict) -> str:
    loc = job.get("location", {})
    if isinstance(loc, dict):
        return loc.get("name", "").strip()
    return str(loc).strip()


# ─────────────────────────────────────────────────────────────
# Quick self-test
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    test_cases = [
        ("Tenstorrent",          "tenstorrent"),
        ("Tenstorrent University","tenstorrentuniversity"),
        ("Groq",                 "groq"),
        ("Cerebras",             "cerebrassystems"),
    ]

    all_passed = True
    for company, slug in test_cases:
        try:
            jobs = fetch(slug)
            print(f"  ✅  {company:<28} {len(jobs):>3} jobs  "
                  f"(e.g. '{jobs[0]['title']}')" if jobs else
                  f"  ✅  {company:<28}   0 jobs  (board empty)")
        except Exception as e:
            print(f"  ❌  {company:<28} FAILED: {e}")
            all_passed = False

    print()
    print("PASS" if all_passed else "FAIL — see errors above")
