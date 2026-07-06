# CSE Market Monitor Agent

Personal Colombo Stock Exchange monitor. Cron runs `monitor.py` every 10 minutes
during market hours (Mon–Fri 09:30–14:30 Asia/Colombo); it detects volume/price
anomalies, new filings, and relevant news for the portfolio in `config.yaml`,
and pushes alerts to Telegram. Claude is called **only** when a rule triggers —
quiet cycles cost nothing.

Models: `claude-haiku-4-5` for batched headline relevance, `claude-sonnet-4-6`
for anomaly interpretation and the 15:00 daily brief.

## VPS setup (~10 lines)

```bash
git clone <this-repo> ~/cse-agent && cd ~/cse-agent
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp .env.example .env          # fill in ANTHROPIC_API_KEY and TELEGRAM_BOT_TOKEN
nano config.yaml              # set telegram.chat_id (message @userinfobot to get it)
python smoke_test.py          # should print ALL CHECKS PASSED
crontab -e                    # add the two lines below
```

Cron (UTC; the script itself also guards Asia/Colombo market hours and exits fast when closed):

```cron
*/10 4-9 * * 1-5 cd ~/cse-agent && venv/bin/python monitor.py
30 9 * * 1-5 cd ~/cse-agent && venv/bin/python daily_brief.py
```

## Notes

- Logs rotate in `cse_agent.log` (1 MB × 3); state lives in `cse_agent.db` (SQLite).
- `fetch_cse.py` uses cse.lk's own JSON endpoints (`companyInfoSummery`,
  `aspiData`, `approvedAnnouncement`). These are undocumented — if alerts stop,
  verify the shapes from the VPS, e.g.
  `curl -X POST https://www.cse.lk/api/companyInfoSummery -d symbol=JKH.N0000 -H "User-Agent: Mozilla/5.0"`
  and adjust the key names in `fetch_cse.py` (fetchers fail soft and log warnings).
- Volume anomaly needs ~20 sessions of history in the DB before it can fire.
- CSE public data can be delayed 10–15 min; every alert carries a reminder.
