# BD Govt Job Alert — Smart Report V3

Free-stack Telegram alerts for Bangladesh government/semi-government recruitment, targeting grades 6–10.

## Fresh-only policy
- Runs at 8 PM Bangladesh time (14:00 UTC), subject to GitHub schedule delays.
- Accepts only explicit publication dates matching the current calendar date in Asia/Dhaka. Yesterday, undated, future, expired and known out-of-range grade records are excluded. Unknown grades are explicitly labelled.
- Google-grounded Gemini results must contain structured records with official publication-source URLs; grounded dates are source-reported, not independently verified against every original document.
- Fallback uses four bounded Teletalk public API searches and explicitly publication-labelled BPSC rows only. Undated listings are withheld, even if active. Limited sources are not exhaustive; a failed/limited search does not prove no new jobs exist.
- No Telegram message when no eligible new job remains. If all four bounded Teletalk searches succeed and return only explicitly dated records or empty lists, an empty fresh result completes successfully with a limited-coverage warning in Actions. If dated coverage is insufficient and no eligible rows are available, the run still fails visibly rather than sending stale listings.
- Group multiple roles from the same identifiable circular; remove tracking parameters and repeated canonical URLs. A shared application portal is shown once per report, with references from subsequent entries, without suppressing distinct jobs.
- Display organization, positions, grade, vacancy, publication date, application start, deadline, source and distinct links; missing fields are labelled. Highlight a deadline within 7 days only for today's new circulars.
- Persist hashed job and specific circular identities in `data/sent_jobs.json` after successful Telegram messages. Serialized delivery jobs commit history to main even after partial delivery failures. No credentials or personal chat information are stored. Do not reset it. Initial history cannot reconstruct messages sent before V3; same-day legacy messages might appear once. Network timeout after Telegram accepted a message, runner interruption or history push failure can still cause a duplicate; exactly-once delivery is not guaranteed.

## Running and verification
- Repository secrets: GEMINI_API_KEY (optional), TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (required).
- GitHub Actions runs tests on pull requests and relevant pushes. Neither sends Telegram messages. Only scheduled or manually dispatched runs on main send eligible alerts.
- The alert job needs repository contents write permission for history persistence. Branch protection must permit its non-force history commits. A failed history push is visible in Actions.
- Manual run: Actions → Daily BD Govt Job Alert → Run workflow → main. Verify Actions logs and Telegram; a run with no new entries intentionally sends nothing.
- Local tests: `python -m pip install -r requirements.txt`, then `python -m unittest -v test_job_alert`.
- Existing secrets and schedule are unchanged. No paid services or new keys required; Gemini and GitHub service quotas still apply.

## Production QA hardening — Government V3.3
Current scheduled start (Bangladesh time): 20:07. This supersedes the original top-of-hour times; staggered minutes reduce peak-hour queue contention but GitHub does not guarantee exact timing. Live delivery fails closed if the permanent history is absent. Ambiguous Telegram responses are quarantined in history instead of automatically replayed (possible missed delivery; inspect Actions errors). Do not delete or restore an older history file. Strict freshness rules and no empty report behavior are retained. No paid dependencies added.
