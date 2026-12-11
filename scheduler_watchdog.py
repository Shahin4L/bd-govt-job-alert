"""Read-only scheduler watchdog. Never replays or changes job history."""
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests
from job_alert import send_telegram

TZ = ZoneInfo("Asia/Dhaka")
SLOTS = {
    "bd-govt-job-alert": [(19,35)],
    "bd-private-job-alert": [(20,0)],
    "bd-boesl-job-alert": [(20,25)],
}

def audit_day(now):
    return (now - timedelta(days=1)).date() if now.hour < 22 else now.date()

def assess(runs, day, slots, now):
    # Match each distinct run to the nearest preceding scheduled slot, allowing
    # a delayed start until the next slot. Report lateness rather than claiming
    # exact cron firing. The final slot may start before midnight.
    expected = [datetime(day.year, day.month, day.day, h, m, tzinfo=TZ) for h,m in slots]
    end = datetime(day.year, day.month, day.day, tzinfo=TZ) + timedelta(days=1)
    results = []
    for i, start in enumerate(expected):
        stop = min(expected[i+1] if i+1<len(expected) else end, now)
        matches = []
        for run in runs:
            if run.get("event") != "schedule": continue
            try: at = datetime.fromisoformat(run["created_at"].replace("Z","+00:00")).astimezone(TZ)
            except (KeyError, ValueError, TypeError): continue
            if start <= at < stop: matches.append((at,run))
        if not matches:
            results.append(f"{start:%H:%M} missing / not observed")
        else:
            at, run = min(matches,key=lambda pair:pair[0])
            delay = int((at-start).total_seconds()/60)
            status = run.get("conclusion") or run.get("status") or "unknown"
            results.append(f"{start:%H:%M} {status} | start +{delay}m")
    return results

def main():
    now = datetime.now(TZ); day = audit_day(now)
    lines = ["🔎 JOB ALERT | Scheduler Health", f"Audit: {day:%d-%b-%Y} (BD)", "━━━━━━━━━━━━━━"]
    for repo,slots in SLOTS.items():
        lines.append(repo)
        try:
            response = requests.get(f"https://api.github.com/repos/Shahin4L/{repo}/actions/runs",
                params={"event":"schedule","per_page":50,"created":f">={day.isoformat()}"},timeout=(10,20),
                headers={"Accept":"application/vnd.github+json"})
            response.raise_for_status()
            runs=[r for r in response.json()["workflow_runs"] if r.get("path","").split("@")[0]==".github/workflows/daily.yml"]
            lines.extend(assess(runs,day,slots,now))
        except (requests.RequestException,ValueError,KeyError,TypeError):
            lines.append("⚠️ GitHub status unavailable; not verified")
    lines.append("Missing or delayed run is not evidence of no jobs. No history reset or automatic replay.")
    send_telegram("\n".join(lines))
    print("Scheduler health report accepted by Telegram API")

if __name__=="__main__": main()
