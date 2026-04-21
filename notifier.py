"""
notifier.py
Sends Discord webhook alerts for new job postings.
Applies keyword filter before firing — only alerts on relevant roles.
"""

import re
import requests

TIMEOUT = 10


def matches_keywords(title: str, keywords: list[str]) -> bool:
    """
    Returns True if title contains any keyword (case-insensitive).
    Returns True unconditionally if keywords list is empty (no filter).
    """
    if not keywords:
        return True
    title_lower = title.lower()
    return any(kw.lower() in title_lower for kw in keywords)


def build_message(company: str, jobs: list[dict]) -> dict:
    """
    Builds a Discord webhook payload for a batch of new jobs at one company.
    Uses Discord embeds for clean formatting.
    """
    # One embed per job, capped at 10 (Discord limit is 10 embeds per message)
    embeds = []
    for job in jobs[:10]:
        embeds.append({
            "title": job["title"],
            "url":   job["url"],
            "color": 0x5865F2,  # Discord blurple
            "fields": [
                {"name": "📍 Location", "value": job["location"] or "Not specified", "inline": True},
                {"name": "🏢 Company",  "value": company,                             "inline": True},
            ],
            "footer": {"text": "job-monitor • apply fast"},
        })

    overflow = len(jobs) - 10
    content = f"🆕 **{len(jobs)} new job{'s' if len(jobs) > 1 else ''} at {company}**"
    if overflow > 0:
        content += f"\n_(...and {overflow} more — check their careers page)_"

    return {"content": content, "embeds": embeds}


def send_discord(webhook_url: str, company: str, jobs: list[dict]) -> bool:
    """
    Posts a Discord alert. Returns True on success, False on failure.
    Silently skips if webhook_url is empty (useful during development).
    """
    if not webhook_url:
        return True  # no-op, not an error

    payload = build_message(company, jobs)
    try:
        resp = requests.post(webhook_url, json=payload, timeout=TIMEOUT)
        resp.raise_for_status()
        return True
    except requests.RequestException as e:
        print(f"  ⚠️  Discord notify failed for {company}: {e}")
        return False


def notify(
    company: str,
    new_jobs: list[dict],
    keywords: list[str],
    webhook_url: str,
    dry_run: bool = False,
) -> list[dict]:
    """
    Main entry point. Filters jobs by keywords, then fires Discord alert.

    Returns the list of jobs that passed the keyword filter
    (so monitor.py knows what actually got alerted).

    dry_run=True: prints what would be sent without hitting Discord.
    """
    filtered = [j for j in new_jobs if matches_keywords(j["title"], keywords)]
    if not filtered:
        return []

    if dry_run:
        print(f"  [dry-run] Would alert {len(filtered)} job(s) at {company}:")
        for j in filtered:
            print(f"    • {j['title']} — {j['location']}")
        return filtered

    send_discord(webhook_url, company, filtered)
    return filtered


# ─────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    from unittest.mock import patch, MagicMock

    jobs = [
        {"id": "1", "title": "RTL Design Verification Intern", "location": "Austin, TX",  "url": "https://example.com/1"},
        {"id": "2", "title": "CUDA Software Intern",           "location": "Remote",      "url": "https://example.com/2"},
        {"id": "3", "title": "Senior ASIC Engineer",           "location": "San Jose, CA","url": "https://example.com/3"},
        {"id": "4", "title": "New Grad — Hardware Engineer",   "location": "Austin, TX",  "url": "https://example.com/4"},
        {"id": "5", "title": "University Recruiting Program",  "location": "Remote",      "url": "https://example.com/5"},
    ]
    keywords = ["intern", "internship", "co-op", "new grad", "university"]

    # ── Test 1: keyword matching ───────────────────────────────
    assert matches_keywords("RTL Design Verification Intern", keywords) == True
    assert matches_keywords("Senior ASIC Engineer", keywords) == False
    assert matches_keywords("Co-op Hardware Design", keywords) == True
    assert matches_keywords("ANYTHING", []) == True   # empty = no filter
    print("  ✅  Test 1 passed: keyword matching")

    # ── Test 2: filter removes non-matching jobs ───────────────
    filtered = [j for j in jobs if matches_keywords(j["title"], keywords)]
    assert len(filtered) == 4  # jobs 1, 2, 4, 5 match; job 3 does not
    assert all(j["id"] != "3" for j in filtered)
    print("  ✅  Test 2 passed: Senior role correctly filtered out")

    # ── Test 3: build_message structure ───────────────────────
    payload = build_message("Tenstorrent", filtered)
    assert "content" in payload
    assert "embeds" in payload
    assert "Tenstorrent" in payload["content"]
    assert len(payload["embeds"]) == 4
    assert payload["embeds"][0]["title"] == "RTL Design Verification Intern"
    assert payload["embeds"][0]["color"] == 0x5865F2
    print("  ✅  Test 3 passed: Discord payload structure correct")

    # ── Test 4: embed cap at 10 ────────────────────────────────
    many_jobs = [{"id": str(i), "title": f"Intern Role {i}", "location": "Remote", "url": f"https://x.com/{i}"} for i in range(15)]
    payload2 = build_message("Groq", many_jobs)
    assert len(payload2["embeds"]) == 10
    assert "5 more" in payload2["content"]
    print("  ✅  Test 4 passed: embed overflow capped at 10")

    # ── Test 5: notify dry_run returns filtered jobs ───────────
    result = notify("Tenstorrent", jobs, keywords, webhook_url="", dry_run=True)
    assert len(result) == 4
    print("  ✅  Test 5 passed: notify dry_run returns correct filtered list")

    # ── Test 6: notify with empty keywords → all jobs pass ────
    result2 = notify("Groq", jobs, [], webhook_url="", dry_run=True)
    assert len(result2) == 5
    print("  ✅  Test 6 passed: empty keyword list passes all jobs")

    # ── Test 7: Discord HTTP call fires correctly ──────────────
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    with patch("requests.post", return_value=mock_resp) as mock_post:
        success = send_discord("https://discord.com/api/webhooks/fake/url", "Cerebras", jobs[:2])
        assert success
        assert mock_post.called
        call_kwargs = mock_post.call_args
        sent_payload = call_kwargs[1]["json"]
        assert "Cerebras" in sent_payload["content"]
    print("  ✅  Test 7 passed: Discord HTTP POST fires with correct payload")

    # ── Test 8: no notification when all jobs filtered out ────
    result3 = notify("Ambarella", [jobs[2]], keywords, webhook_url="", dry_run=True)
    assert result3 == []
    print("  ✅  Test 8 passed: no alert when all jobs filtered out")

    print()
    print("PASS — all 8 tests passed")
