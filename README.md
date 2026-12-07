# BD Govt Job Alert

Daily Telegram alerts for Bangladesh government/semi-government recruitment, targeting grades 6–10 and the existing 24–48 hour publication and 7-day deadline windows.

- Runs at 8 PM Bangladesh time (14:00 UTC), subject to GitHub schedule delays.
- Run manually under Actions → Daily BD Govt Job Alert → Run workflow. Relevant pushes to main also run tests and send an alert.
- Repository secrets: GEMINI_API_KEY (optional, enables grounded AI report), TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (required).
- Gemini quota, connectivity, or ungrounded response: automatically reads public Teletalk Alljobs and BPSC listings. This limited mode is explicitly unverified; it cannot guarantee grade, date, vacancy count, or deadline accuracy and may miss listings. Verify the official circular before applying.
- If both sources produce no extractable entries, the bot sends a warning with source links and the workflow fails visibly. Telegram delivery errors also fail visibly.
- No billing changes or additional API keys required for fallback.
- Local tests: `python -m pip install -r requirements.txt`, then `python -m unittest -v test_job_alert`.
- Gemini quota: https://ai.dev/rate-limit ; GitHub Actions logs show the active mode and Telegram delivery status without printing credentials.
