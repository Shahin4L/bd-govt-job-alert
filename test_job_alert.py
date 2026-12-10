import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import job_alert as j

NOW = j.datetime(2026, 12, 7, 20, tzinfo=j.TZ)
TODAY = NOW.date()


def row(**kw):
    data = dict(organization="Example Agency", title="Engineer", grade=[9],
                published_date="2026-12-07", deadline="2026-12-10",
                application_url="https://example.teletalk.com.bd/",
                circular_url="https://example.gov.bd/notices/42",
                publication_source_url="https://example.gov.bd/notices/42", vacancy=2)
    data.update(kw)
    return data


class JobAlertTests(unittest.TestCase):
    def test_strict_today_and_grade(self):
        rows = [row(), row(published_date="2026-12-06"), row(published_date=None),
                row(published_date="2026-12-08"), row(deadline="2026-12-06"),
                row(grade=[12]), row(publication_source_url=None)]
        self.assertEqual(len(j.select_jobs(rows, TODAY, [])), 1)

    def test_dhaka_midnight(self):
        self.assertEqual(j.date_value("2026-12-06T18:01:00Z"), TODAY)
        self.assertIsNone(j.date_value("today"))

    def test_urls_canonical_and_safe(self):
        self.assertEqual(j.official_url("", "https://EXAMPLE.gov.bd/notices/42/?utm_source=x&b=2&a=1#x"),
                         "https://example.gov.bd/notices/42?a=1&b=2")
        self.assertIsNone(j.official_url("", "https://example.gov.bd.evil.test/notice"))
        self.assertIsNone(j.official_url("", "https://user@example.gov.bd/notices/42"))
        self.assertIsNone(j.official_url("https://example.gov.bd/", ""))

    def test_same_circular_merges_roles_and_tracking(self):
        jobs = j.select_jobs([row(), row(title="Officer", grade=[8], circular_url="https://example.gov.bd/notices/42?utm_medium=x"), row()], TODAY, [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["titles"], ["Engineer", "Officer"])
        self.assertEqual(jobs[0]["grade"], "8, 9")
        message = j.report_batches(jobs, NOW, "test")[0][0]
        self.assertEqual(message.count("https://example.gov.bd/notices/42"), 1)

    def test_shared_portal_different_circulars(self):
        jobs = j.select_jobs([row(), row(title="Officer", circular_url="https://example.gov.bd/notices/43",
                         publication_source_url="https://example.gov.bd/notices/43")], TODAY, [])
        self.assertEqual(len(jobs), 2)
        report = "\n".join(m for m, _ in j.report_batches(jobs, NOW, "test"))
        self.assertEqual(report.count("https://example.teletalk.com.bd/"), 1)

    def test_previous_delivery_is_excluded(self):
        job = j.select_jobs([row()], TODAY, [])[0]
        self.assertEqual(j.select_jobs([row(title="Changed title")], TODAY, job["keys"]), [])
        self.assertEqual(j.select_jobs([row()], TODAY, job["keys"]), [])

    def test_unknown_grade_is_marked(self):
        jobs = j.select_jobs([row(grade=None)], TODAY, [])
        self.assertEqual(len(jobs), 1)
        self.assertIn("গ্রেড: যাচাই প্রয়োজন", j.report_batches(jobs, NOW, "test")[0][0])

    def test_api_requires_explicit_publication_date(self):
        base = {"job_title": "Engineer", "org_name": "Agency", "deadline_date": "2026-12-10",
                "application_site_url": "https://example.teletalk.com.bd/"}
        rows = j.api_rows([base, dict(base, created_at="2026-12-07"),
                           dict(base, published_date="2026-12-06"),
                           dict(base, published_date="2026-12-07")], NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(j.select_jobs(rows, TODAY, [])), 1)

    def test_bpsc_requires_labelled_publication_date(self):
        html = '<tr><td><time itemprop="datePublished" datetime="2026-12-07"></time><a href="/notices/42">নিয়োগ বিজ্ঞপ্তি</a></td></tr>'
        self.assertEqual(len(j.bpsc_rows(html, NOW)), 1)
        self.assertEqual(j.bpsc_rows(html.replace('itemprop="datePublished"', ''), NOW), [])

    def test_state_roundtrip_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sent.json"
            self.assertEqual(j.load_state(p), {"keys": []})
            j.save_state({"keys": ["a", "a", "b"]}, p)
            self.assertEqual(j.load_state(p), {"keys": ["a", "b"]})
            p.write_text("bad")
            with self.assertRaises(j.AlertError):
                j.load_state(p)

    def test_pages_are_bounded_and_no_repeated_link(self):
        rows = [row(title=f"Role {n}", circular_url=f"https://example.gov.bd/notices/{n}",
                    publication_source_url=f"https://example.gov.bd/notices/{n}") for n in range(50)]
        jobs = j.select_jobs(rows, TODAY, [])
        batches = j.report_batches(jobs, NOW, "test")
        self.assertGreater(len(batches), 1)
        self.assertTrue(all(j.units(m) <= 4096 for m, _ in batches))
        self.assertEqual("\n".join(m for m, _ in batches).count("https://example.teletalk.com.bd/"), 1)
        self.assertEqual(set.union(*(ids for _, ids in batches)), set.union(*(job["keys"] for job in jobs)))

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("job_alert.requests.post")
    def test_quota_error(self, post):
        post.return_value.status_code = 429
        with self.assertRaisesRegex(j.AlertError, "429"):
            j.ask_gemini(NOW)

    @patch("job_alert.save_state")
    @patch("job_alert.send_telegram")
    @patch("job_alert.load_state", return_value={"keys": []})
    @patch("job_alert.ask_gemini", return_value=[])
    def test_empty_report_not_sent(self, gemini, load, send, save):
        self.assertEqual(j.main(), 0)
        send.assert_called_once(); self.assertIn("New eligible jobs: 0", send.call_args.args[0])
        save.assert_not_called()

    @patch("job_alert.send_telegram", side_effect=j.AlertError("Telegram error"))
    @patch("job_alert.save_state")
    @patch("job_alert.report_batches", return_value=[("sample", {"a"})])
    @patch("job_alert.select_jobs", return_value=[{}])
    @patch("job_alert.ask_gemini", return_value=[])
    @patch("job_alert.load_state", return_value={"keys": []})
    def test_failed_send_not_marked_delivered(self, load, gemini, select, batches, save, send):
        self.assertEqual(j.main(), 1)
        save.assert_not_called()

    @patch("job_alert.send_telegram", side_effect=[None, j.AlertError("Telegram error")])
    @patch("job_alert.save_state")
    @patch("job_alert.report_batches", return_value=[("first", {"a"}), ("second", {"b"})])
    @patch("job_alert.select_jobs", return_value=[{}, {}])
    @patch("job_alert.ask_gemini", return_value=[])
    @patch("job_alert.load_state", return_value={"keys": []})
    def test_partial_send_checkpoints_first_page(self, load, gemini, select, batches, save, send):
        self.assertEqual(j.main(), 1)
        save.assert_called_once_with({"keys": ["a"]})

    @patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "secret", "TELEGRAM_CHAT_ID": "test"})
    @patch("job_alert.requests.post")
    def test_telegram_failure_safe(self, post):
        post.return_value = Mock(ok=False, status_code=403)
        post.return_value.json.return_value = {"ok": False}
        with self.assertRaisesRegex(j.AlertError, "Telegram HTTP 403"):
            j.send_telegram("hello")


class AdditionalReportTests(unittest.TestCase):
    def test_labelled_bangla_publication_date(self):
        html = '<tr><td>প্রকাশের তারিখ: ০৭-১২-২০২৬</td><td><a href="/notices/42">নিয়োগ বিজ্ঞপ্তি</a></td></tr>'
        self.assertEqual(len(j.bpsc_rows(html, NOW)), 1)
        self.assertEqual(j.bpsc_rows(html.replace("প্রকাশের তারিখ", "শেষ তারিখ"), NOW), [])
        self.assertEqual(j.bpsc_rows(html.replace("০৭-", "০৬-"), NOW), [])

    def test_bridging_sources_merge_two_groups(self):
        a = row(title="Engineer", circular_url="https://example.gov.bd/notices/42", publication_source_url="https://example.gov.bd/notices/42")
        b = row(title="Officer", circular_url="https://example.gov.bd/notices/43", publication_source_url="https://example.gov.bd/notices/43")
        bridge = row(title="Director", circular_url="https://example.gov.bd/notices/42", publication_source_url="https://example.gov.bd/notices/43")
        jobs = j.select_jobs([a, b, bridge], TODAY, [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(set(jobs[0]["titles"]), {"Engineer", "Officer", "Director"})
        self.assertEqual(j.select_jobs([b], TODAY, jobs[0]["keys"]), [])


class FallbackStatusTests(unittest.TestCase):
    @patch("job_alert.time.sleep")
    @patch("job_alert.requests.get")
    def test_empty_successful_fallback(self, get, sleep):
        api = Mock()
        api.json.return_value = {"govtJobs": []}
        bpsc = Mock(text="<html></html>")
        get.side_effect = [api, api, api, api, bpsc]
        rows, warnings, usable = j.fallback_rows(NOW)
        self.assertEqual(rows, [])
        self.assertTrue(usable)
        self.assertTrue(warnings)

    @patch("job_alert.time.sleep")
    @patch("job_alert.requests.get")
    def test_undated_fallback_not_usable(self, get, sleep):
        api = Mock()
        api.json.return_value = {"govtJobs": [{"job_title": "Engineer"}]}
        get.side_effect = [api, api, api, api, Mock(text="<html></html>")]
        rows, warnings, usable = j.fallback_rows(NOW)
        self.assertEqual(rows, [])
        self.assertFalse(usable)

    @patch("job_alert.time.sleep")
    @patch("job_alert.requests.get", side_effect=j.requests.RequestException("offline"))
    def test_total_outage_not_usable(self, get, sleep):
        rows, warnings, usable = j.fallback_rows(NOW)
        self.assertEqual(rows, [])
        self.assertFalse(usable)

    @patch("job_alert.send_telegram")
    @patch("job_alert.load_state", return_value={"keys": []})
    @patch("job_alert.ask_gemini", side_effect=j.AlertError("Gemini HTTP 429"))
    @patch("job_alert.fallback_rows", return_value=([], ["limited"], True))
    def test_degraded_empty_success_without_telegram(self, fallback, gemini, load, send):
        self.assertEqual(j.main(), 0)
        send.assert_called_once(); self.assertIn("Warning: Gemini unavailable", send.call_args.args[0])

    @patch("job_alert.send_telegram")
    @patch("job_alert.load_state", return_value={"keys": []})
    @patch("job_alert.ask_gemini", side_effect=j.AlertError("Gemini HTTP 429"))
    @patch("job_alert.fallback_rows", return_value=([], ["unavailable"], False))
    def test_real_source_failure_without_telegram(self, fallback, gemini, load, send):
        self.assertEqual(j.main(), 1)
        send.assert_called_once(); self.assertIn("Source coverage unavailable", send.call_args.args[0])


class ProductionSafetyTests(unittest.TestCase):
    @patch.dict("os.environ", {"REQUIRE_DELIVERY_HISTORY": "1"})
    def test_missing_live_history_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(j.AlertError):
                j.load_state(Path(tmp) / "missing.json")

    @patch("job_alert.send_telegram", side_effect=j.DeliveryUncertain("uncertain"))
    @patch("job_alert.save_state")
    @patch("job_alert.report_batches", return_value=[("sample", {"a"})])
    @patch("job_alert.select_jobs", return_value=[{}])
    @patch("job_alert.ask_gemini", return_value=[])
    @patch("job_alert.load_state", return_value={"keys": []})
    def test_uncertain_delivery_quarantined(self, load, gemini, select, batches, save, send):
        self.assertEqual(j.main(), 1)
        save.assert_called_once_with({"keys": ["a"]})

    @patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "test", "TELEGRAM_CHAT_ID": "test"})
    @patch("job_alert.requests.post", side_effect=j.requests.Timeout())
    def test_timeout_not_retried(self, post):
        with self.assertRaises(j.DeliveryUncertain):
            j.send_telegram("test")
        self.assertEqual(post.call_count, 1)




class RecoveryWindowTests(unittest.TestCase):
    @patch.dict("os.environ", {"JOB_RECOVERY_DAYS": "2"})
    def test_bounded_publication_recovery(self):
        from datetime import date, timedelta
        today = date(2026, 12, 10)
        self.assertTrue(j.publication_in_window(today, today))
        self.assertTrue(j.publication_in_window(today - timedelta(days=2), today))
        self.assertFalse(j.publication_in_window(today - timedelta(days=3), today))
        self.assertFalse(j.publication_in_window(today + timedelta(days=1), today))
        self.assertFalse(j.publication_in_window(None, today))

if __name__ == "__main__":
    unittest.main()
