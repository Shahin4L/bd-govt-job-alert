import unittest
from unittest.mock import patch, Mock
import job_alert as j


class JobAlertTests(unittest.TestCase):
    def test_teletalk_listing(self):
        html = '<div><h4>Example Agency (EXA)</h4><a href="/jobs/government/42">See Openings</a></div><h4>Private Jobs</h4>'
        self.assertEqual(j.parse_source("Teletalk Alljobs", j.SOURCES[0][1], html),
                         [("Example Agency (EXA)", "https://alljobs.teletalk.com.bd/jobs/government/42")])

    def test_bpsc_listing(self):
        html = '<a href="/circular">বিজ্ঞপ্তির ক্রমিক নম্বর ৭৮-৮২ (উচ্চতর)</a><a href="/other">অন্যান্য</a>'
        self.assertEqual(len(j.parse_source("BPSC", j.SOURCES[1][1], html)), 1)
        self.assertIsNone(j.official_url(j.SOURCES[0][1], "https://evil.example/job"))

    def test_api_entries_filters_expired_and_deduplicates(self):
        now = j.datetime(2026, 12, 7, tzinfo=j.ZoneInfo("Asia/Dhaka"))
        row = {"job_title": "Engineer", "org_name": "Agency", "deadline_date": "2026-12-10",
               "vacancy": 2, "application_site_url": "https://example.teletalk.com.bd/"}
        old = dict(row, deadline_date="2026-12-06")
        entries = j.api_job_entries([row, row, old], now)
        self.assertEqual(len(entries), 1)
        self.assertIn("৭ দিনের মধ্যে", entries[0][0])
        self.assertIn("যাচাই প্রয়োজন", entries[0][0])

    def test_message_chunks(self):
        text = ("বাংলা তথ্য\n" * 900).strip()
        chunks = j.split_message(text)
        self.assertTrue(all(len(c) <= 3500 for c in chunks))
        self.assertEqual("\n".join(chunks), text)

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("job_alert.requests.post")
    def test_quota_error(self, post):
        post.return_value.status_code = 429
        with self.assertRaisesRegex(j.AlertError, "429"):
            j.ask_gemini()

    @patch("job_alert.send_telegram")
    @patch("job_alert.fallback_report", return_value=("limited report", 2))
    @patch("job_alert.ask_gemini", side_effect=j.AlertError("Gemini HTTP 429"))
    def test_fallback_delivery(self, gemini, fallback, send):
        self.assertEqual(j.main(), 0)
        self.assertIn("limited report", send.call_args.args[0])

    @patch("job_alert.send_telegram")
    @patch("job_alert.fallback_report", return_value=("warning", 0))
    @patch("job_alert.ask_gemini", side_effect=j.AlertError("Gemini HTTP 429"))
    def test_empty_fallback_is_failure(self, gemini, fallback, send):
        self.assertEqual(j.main(), 1)
        send.assert_called_once()

    @patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "secret", "TELEGRAM_CHAT_ID": "test"})
    @patch("job_alert.requests.post")
    def test_telegram_failure_safe(self, post):
        post.return_value = Mock(ok=False, status_code=403)
        post.return_value.json.return_value = {"ok": False}
        with self.assertRaisesRegex(j.AlertError, "Telegram HTTP 403"):
            j.send_telegram("hello")


if __name__ == "__main__":
    unittest.main()
