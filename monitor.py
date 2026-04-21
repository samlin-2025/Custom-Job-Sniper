"""
monitor.py
Main entry point. Loads config, fetches all companies,
diffs against state, and fires notifications for new jobs.

Usage:
    python3 monitor.py              # normal run
    python3 monitor.py --dry-run    # print alerts, don't hit Discord
    python3 monitor.py --baseline   # snapshot current state silently (first-run setup)
"""

import argparse
import sys
import traceback
from datetime import datetime

import yaml

import differ
import greenhouse
import notifier
import scraper

CONFIG_FILE = "config.yaml"


# ─────────────────────────────────────────────────────────────
# Config loader
# ─────────────────────────────────────────────────────────────

def load_config(path: str = CONFIG_FILE) -> dict:
    with open(path) as f:
        cfg = yaml.safe_load(f)

    # Validate required keys
    assert "companies" in cfg, "config.yaml missing 'companies'"
    assert isinstance(cfg["companies"], list), "'companies' must be a list"

    cfg.setdefault("keywords", [])
    cfg.setdefault("notify", {})
    cfg["notify"].setdefault("discord_webhook", "")

    return cfg


# ─────────────────────────────────────────────────────────────
# Per-company fetch (routes to correct backend)
# ─────────────────────────────────────────────────────────────

def fetch_company(company_cfg: dict) -> list[dict]:
    ats = company_cfg.get("ats", "custom")
    if ats == "greenhouse":
        return greenhouse.fetch(company_cfg["slug"])
    else:
        return scraper.fetch(company_cfg)


# ─────────────────────────────────────────────────────────────
# Main run
# ─────────────────────────────────────────────────────────────

def run(dry_run: bool = False, baseline: bool = False) -> dict:
    """
    Executes one full monitoring cycle.

    Returns a summary dict:
    {
        "checked":  int,   # companies successfully fetched
        "errors":   int,   # companies that failed to fetch
        "alerted":  int,   # jobs that triggered notifications
        "results":  list,  # per-company breakdown
    }
    """
    cfg      = load_config()
    state    = differ.load_state()
    keywords = cfg["keywords"]
    webhook  = cfg["notify"]["discord_webhook"]

    summary = {"checked": 0, "errors": 0, "alerted": 0, "results": []}
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{'─'*54}")
    print(f"  job-monitor  |  {ts}")
    if baseline:
        print("  MODE: baseline (snapshot only, no alerts)")
    elif dry_run:
        print("  MODE: dry-run (no Discord messages sent)")
    print(f"{'─'*54}")

    for company_cfg in cfg["companies"]:
        name = company_cfg["name"]
        print(f"\n  [{name}]")

        # 1. Fetch
        try:
            fresh = fetch_company(company_cfg)
            print(f"    fetched {len(fresh)} jobs")
            summary["checked"] += 1
        except Exception as e:
            print(f"    ❌ fetch error: {e}")
            summary["errors"] += 1
            summary["results"].append({"company": name, "status": "error", "error": str(e)})
            continue

        # 2. Diff
        new_jobs = differ.find_new_jobs(name, fresh, state)
        print(f"    {len(new_jobs)} new job(s) detected")

        # 3. Baseline mode: just snapshot, never alert
        if baseline:
            differ.commit(name, fresh, state)
            summary["results"].append({"company": name, "status": "baselined", "total": len(fresh)})
            continue

        # 4. Notify
        if new_jobs:
            alerted = notifier.notify(
                company=name,
                new_jobs=new_jobs,
                keywords=keywords,
                webhook_url=webhook,
                dry_run=dry_run,
            )
            print(f"    ✅ alerted {len(alerted)} job(s) after keyword filter")
            summary["alerted"] += len(alerted)
        else:
            alerted = []

        # 5. Commit updated state
        differ.commit(name, fresh, state)
        summary["results"].append({
            "company": name,
            "status":  "ok",
            "fetched": len(fresh),
            "new":     len(new_jobs),
            "alerted": len(alerted),
        })

    print(f"\n{'─'*54}")
    print(f"  done — checked {summary['checked']} | "
          f"errors {summary['errors']} | "
          f"alerted {summary['alerted']}")
    print(f"{'─'*54}\n")

    return summary


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Job monitor")
    parser.add_argument("--dry-run",  action="store_true", help="Print alerts without sending to Discord")
    parser.add_argument("--baseline", action="store_true", help="Snapshot current state without alerting")
    args = parser.parse_args()

    summary = run(dry_run=args.dry_run, baseline=args.baseline)
    sys.exit(1 if summary["errors"] == summary["checked"] and summary["checked"] > 0 else 0)


if __name__ == "__main__":
    main()
