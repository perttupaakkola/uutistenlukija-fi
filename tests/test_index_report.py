"""The fixed G3 sample and consecutive complete web-search comparisons."""
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest

from news_mvp import index_policy as policy, index_report as report


class Report(unittest.TestCase):
    def setUp(self):
        self.cohort = report.load_cohort()
        self.end = date(2026, 12, 10)
        self.news = self.cohort["offered_news"]
        self.services = self.cohort["performance_groups"]["ongoing_services"]

    def test_baseline_is_fixed_and_does_not_infer_http_or_google_results(self):
        folder = report.COHORT.parent
        baseline = json.loads((folder / "index_inspection_baseline.json").read_text())
        self.assertEqual(len(self.news), 405)
        self.assertEqual(len(self.cohort["guides"]), 33)
        self.assertEqual(baseline["inventory"]["exclusions"], 962)
        self.assertEqual(baseline["inventory"]["sitemap_exclusion_overlap"], [])
        self.assertEqual(baseline["inventory"]["offered_news"], 406)
        self.assertEqual(len(baseline["inventory"]["news_added"]), 1)
        self.assertEqual(len(baseline["samples"]), 30)
        self.assertEqual([(r["group"], r["path"]) for r in baseline["samples"]],
                         [(group, path) for group, rows in self.cohort["samples"].items() for path in rows])
        for row in baseline["samples"]:
            self.assertTrue(row["local_match"])
            self.assertEqual(row["observed"]["canonicals"], [policy.ORIGIN + row["path"]])
            for field in ("served_status", "selected_canonical", "indexing_reason", "last_crawl"):
                self.assertEqual(row["observed"][field], "unknown")
        parity = json.loads((folder / "index_archive_parity.json").read_text())
        self.assertEqual([pair["source"] for pair in parity["pairs"]], [f"/sivu/{n}/" for n in range(2, 47)])
        self.assertEqual(sum(pair["stories"] for pair in parity["pairs"]), 1367 - 30)
        for pair in parity["pairs"]:
            self.assertEqual(pair["target"], "/tuoreimmat" + pair["source"])

    def test_keep_missing_pages_and_distinguish_intent_from_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sitemap.xml").write_text(
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f'<url><loc>{policy.ORIGIN}/</loc></url></urlset>')
            (root / "index.html").write_text('<meta name="robots" content="noindex,follow">')
            inspected = {"/": {"served_status": 503, "selected_canonical": policy.ORIGIN + "/other/"}}
            result = report.report(root, {"inspections": inspected})
            self.assertEqual(len(result["samples"]), 30)
            self.assertEqual(result["performance"], "unknown")
            self.assertFalse(any(row["local_match"] for row in result["samples"]))
            home = next(row for row in result["samples"] if row["path"] == "/")
            self.assertEqual(home["intended"]["status"], 200)
            self.assertEqual(home["observed"]["served_status"], 503)
            self.assertEqual(home["observed"]["selected_canonical"], policy.ORIGIN + "/other/")
            self.assertEqual(home["observed"]["last_crawl"], "unknown")
            self.assertEqual(result["samples"][0]["observed"]["local_html"], "missing")
            with self.assertRaises(ValueError):
                report.report(root, {"inspections": {"/different/": {}}})

    def day(self, age):
        return {"date": (self.end - timedelta(days=age)).isoformat(),
                "final": True, "complete": True, "pages": [], "brand_queries": []}

    @staticmethod
    def row(path, impressions=3, clicks=1, position=5):
        return dict(path=path, impressions=impressions, clicks=clicks, position=position)

    def test_complete_adjacent_windows_unique_pages_and_weighted_position(self):
        days = [self.day(age) for age in range(56)]
        for day in days:
            day["pages"] = [self.row(self.services[0]), self.row(self.services[1], 1, 0, 9)]
            day["brand_queries"] = [self.row(self.services[0], 1, 0)]
        result = report.comparisons(self.cohort, {"days": days}, self.end)
        for key, length in (("faults_7_days", 7), ("recovery_28_days", 28)):
            old, new = result[key]["previous"], result[key]["current"]
            self.assertEqual(old["start"], (self.end - timedelta(days=2 * length - 1)).isoformat())
            self.assertEqual(old["end"], (self.end - timedelta(days=length)).isoformat())
            self.assertEqual(new["start"], (self.end - timedelta(days=length - 1)).isoformat())
            self.assertEqual(new["end"], self.end.isoformat())
            metrics = new["groups"]["ongoing_services"]
            self.assertEqual(metrics["pages_with_impressions"], 2)
            self.assertEqual(metrics["pages_with_clicks"], 1)
            self.assertEqual(metrics["clicks"], length)
            self.assertEqual(metrics["impressions"], 4 * length)
            self.assertEqual(metrics["average_position"], 6)
            self.assertEqual(new["groups"]["brand_queries"]["impressions"], length)
            self.assertEqual(new["groups"]["original_reports"]["status"], "unknown")

    def test_missing_partial_nonfinal_and_ambiguous_evidence_is_never_zero_filled(self):
        days = [self.day(age) for age in range(7)]
        for day in days:
            day["pages"] = [self.row(self.services[0])]
        for field in ("complete", "final"):
            days[2][field] = False
            result = report.comparisons(self.cohort, {"days": days}, self.end)
            metrics = result["faults_7_days"]["current"]["groups"]["ongoing_services"]
            self.assertEqual(metrics["status"], "unknown")
            self.assertNotIn("impressions", metrics)
            days[2][field] = True
        with self.assertRaises(ValueError):
            report.comparisons(self.cohort, {"days": days + days[:1]}, self.end)
        days[0]["pages"] *= 2
        with self.assertRaises(ValueError):
            report.comparisons(self.cohort, {"days": days}, self.end)
        days[0]["pages"] = [self.row(self.services[0], position=float("nan"))]
        with self.assertRaises(ValueError):
            report.comparisons(self.cohort, {"days": days}, self.end)

    def test_two_nonseasonal_groups_twice_no_seasonal_or_brand_shortcut(self):
        days = [self.day(age) for age in range(21)]
        for age, day in enumerate(days):
            count = 3 - age // 7
            seasonal = self.cohort["performance_groups"]["seasonal"][:count]
            day["pages"] = [self.row(path) for path in self.services[:count] + self.news[:count] + seasonal]
            day["brand_queries"] = [self.row(path) for path in self.services[:count]]
        export = {"days": days}
        result = report.comparisons(self.cohort, export, self.end)
        self.assertEqual(result["expansion_review"], "insufficient_evidence")
        export["original_reports"] = self.news[:3]
        result = report.comparisons(self.cohort, export, self.end)
        self.assertEqual(result["expansion_review"], "consider")
        self.assertEqual(result["improved_both_weeks"], ["ongoing_services", "original_reports"])
        days[-1]["complete"] = False
        result = report.comparisons(self.cohort, export, self.end)
        self.assertEqual(result["expansion_review"], "insufficient_evidence")
