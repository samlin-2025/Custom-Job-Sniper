# job-monitor

Watches a curated list of AI hardware company career pages and pings you on Discord the moment a new internship or new-grad role appears. Runs every 15 minutes on GitHub Actions — free, no server needed.

---

## How it works

```
GitHub Actions (every 15 min)
  → fetch jobs via Greenhouse API (Tenstorrent, Groq, Cerebras)
  → fetch jobs via HTML scraper (Ambarella, custom pages)
  → diff against state.json (cached between runs)
  → keyword filter (intern / new grad / university / co-op)
  → Discord webhook alert with title, location, apply link
```

---

## Setup (5 minutes)

### 1. Fork / clone this repo

```bash
git clone https://github.com/YOUR_USERNAME/job-monitor
cd job-monitor
```

### 2. Create a Discord webhook

1. Open any Discord channel → Edit Channel → Integrations → Webhooks → New Webhook
2. Copy the webhook URL
3. In your GitHub repo: **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `DISCORD_WEBHOOK`
   - Value: your webhook URL

### 3. Baseline run (one-time setup)

Run this **once** to snapshot current job listings without alerting.
Otherwise your first real run will spam every existing job as "new."

Go to **Actions → Job Monitor → Run workflow → mode: baseline → Run**

Or locally:
```bash
pip install -r requirements.txt
playwright install chromium
python3 monitor.py --baseline
```

### 4. That's it

The workflow runs automatically every 15 minutes.
You'll get a Discord message like this when something new posts:

```
🆕 1 new job at Tenstorrent
[RTL Design Verification Intern]   📍 Austin, TX   🏢 Tenstorrent
                                   apply fast ↗
```

---

## Customizing your company list

Edit `config.yaml`:

```yaml
# Add a Greenhouse company (find slug in their job board URL):
- name: SomeStartup
  ats: greenhouse
  slug: somestartup          # from job-boards.greenhouse.io/somestartup

# Add a Lever company:
# (coming soon — add scraper entry for now)

# Add any custom career page:
- name: d-Matrix
  ats: custom
  url: "https://www.d-matrix.ai/careers"
```

### Finding the Greenhouse slug

If a company's job board URL is `job-boards.greenhouse.io/tenstorrent`,
the slug is `tenstorrent`. Check these to find your target companies:

- `job-boards.greenhouse.io/SLUG`
- `boards.greenhouse.io/SLUG`

### Keyword filter

Only get alerted for roles matching these keywords (case-insensitive):

```yaml
keywords:
  - intern
  - internship
  - co-op
  - new grad
  - university
```

Set to `keywords: []` to get alerted on every new posting.

---

## Running locally

```bash
# Normal run (sends real Discord alerts)
python3 monitor.py

# Dry run (prints what would be alerted, no Discord)
python3 monitor.py --dry-run

# Baseline (snapshot current state silently)
python3 monitor.py --baseline
```

---

## Project structure

```
job-monitor/
├── config.yaml          # company list, keywords, webhook
├── state.json           # auto-generated — tracks known job IDs
├── monitor.py           # main orchestrator
├── greenhouse.py        # Greenhouse JSON API fetcher
├── scraper.py           # HTML/Playwright fallback
├── differ.py            # new-job detection + state management
├── notifier.py          # Discord webhook + keyword filter
├── requirements.txt
└── .github/
    └── workflows/
        └── monitor.yml  # GitHub Actions scheduler
```

---

## Troubleshooting

**"No alerts after baseline"** — working as intended. Baseline silently snapshots all current jobs. Only *newly posted* jobs after that point will alert.

**Ambarella / Workday alerts not working** — Workday pages sometimes change their HTML structure. Run `python3 monitor.py --dry-run` locally to debug. You may need to update `_parse_workday()` in `scraper.py`.

**GitHub Actions only runs every ~15-20 min** — GitHub has ~1 min scheduling jitter on free plans. This is normal.

**Want Slack instead of Discord?** — Slack incoming webhooks accept the same JSON format. Swap the URL and remove the `embeds` key; use `text` instead.
