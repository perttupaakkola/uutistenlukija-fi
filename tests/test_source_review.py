"""Private correction inputs must never become releases or mutate evidence."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from news_mvp import source_review as review
from news_mvp.editorial import digest, validate_review


class SourceReview(unittest.TestCase):
    def setUp(self):
        source = {"id": "A", "title": "Kaupunki avaa kirjaston", "publisher": "Kaupunki",
                  "url": "https://kaupunki.fi/kirjasto", "text": "Kirjasto avataan torstaina. " * 12}
        packet = {"sources": [source], "story_key": "url:" + source["url"]}
        draft = {"category": "Kotimaa", "title": "Kirjasto avataan", "summary": "Avajaiset ovat keskiviikkona.",
                 "paragraphs": [{"text": "Kirjasto avataan keskiviikkona.", "source_ids": ["A"]},
                                {"text": "Kaupunki ilmoitti päivästä.", "source_ids": ["A"]}]}
        vote = {"approved": True, "draft_sha256": digest(draft), "reasons": ["Synthetic predecessor."]}
        self.row = {"id": digest(packet["story_key"]), "created_at": "2026-12-10T09:30:00+00:00",
                    "status": "rendered", "publication_status": "deployed",
                    "source_url": source["url"], "story_key": packet["story_key"],
                    "packet": json.dumps(packet), "packet_sha": digest(packet),
                    "draft": json.dumps(draft), "draft_sha": digest(draft), "review": json.dumps(vote)}
        candidate = copy.deepcopy(draft)
        candidate["summary"] = "Avajaiset ovat torstaina."
        candidate["paragraphs"][0]["text"] = "Kirjasto avataan torstaina."
        candidate["paragraphs"].append({"text": "Kaupunki tiedotti asiasta.", "source_ids": ["A"]})
        self.case = {key: self.row[key] for key in ("created_at", "packet_sha", "draft_sha")}
        self.case.update(decision="rewrite", proposal=candidate, public_note="Avajaispäivä korjattu.",
                         reason="The city says Thursday.", review_sha=digest(vote))
        self.cases = {self.row["id"]: self.case}

    def test_one_proposal_immutable_no_review_or_publication_fields(self):
        original = copy.deepcopy((self.row, self.cases))
        result = review.preflight(self.row, self.cases)
        self.assertEqual(original, (self.row, self.cases))
        self.assertTrue(result["private_only"])
        self.assertEqual(result["retained"], {"A": [1, 2, 3]})
        self.assertEqual(result["manuscript_sha256"], digest(self.case["proposal"]))
        self.assertEqual(result["predecessor"]["created_at"], self.row["created_at"])
        self.assertIn(self.row["id"][:12], result["predecessor"]["route"])
        self.assertFalse({"approved", "review", "image", "packet", "dateModified", "draft"} & set(result))
        with self.assertRaises(ValueError):
            validate_review(json.loads(self.row["review"]), result["manuscript"])

    def test_stale_bytes_rebound_previous_vote_and_cohort_drift(self):
        for key, changed in (("id", "c" * 64), ("created_at", "other"), ("publication_status", "unknown"),
                             ("packet_sha", "a" * 64), ("draft_sha", "a" * 64),
                             ("draft", self.row["draft"].replace("avataan", "muuttuu")),
                             ("review", self.row["review"].replace("Synthetic", "Other"))):
            with self.subTest(key=key), self.assertRaises((ValueError, KeyError)):
                review.preflight({**self.row, key: changed}, self.cases)
        vote = {**json.loads(self.row["review"]), "approved": False}
        self.row["review"] = json.dumps(vote)
        self.case["review_sha"] = digest(vote)
        with self.assertRaises(ValueError):
            review.preflight(self.row, self.cases)
        with self.assertRaisesRegex(ValueError, "drift"):
            review.report([], self.cases)

    def test_no_control_injection_wire_or_unknown_citation(self):
        for extra in ({"image": {}}, {"approved": True}, {"title": "STT kertoo avajaisista"},
                      {"summary": "Ylen mukaan kirjasto avataan."},
                      {"paragraphs": [{"text": "Asia", "source_ids": ["Z"]}] * 2}):
            cases = copy.deepcopy(self.cases)
            cases[self.row["id"]]["proposal"].update(extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                review.preflight(self.row, cases)

    def test_sqlite_invocation_is_readonly_and_query_is_fixed(self):
        with patch.object(review.subprocess, "run") as call:
            call.return_value.stdout = "[]"
            review.load_rows(Path(__file__))
        args, = call.call_args.args
        self.assertEqual(args[:3], ["sqlite3", "-readonly", "-json"])
        self.assertEqual(args[-1], review.QUERY)
        self.assertTrue(review.QUERY.strip().startswith("SELECT"))
        self.assertNotIn(";", review.QUERY)

    def test_review_inventory_and_proposed_citation_scope(self):
        cases = json.loads(review.CASES.read_text())
        self.assertEqual(len(cases), 106)
        self.assertEqual(sum("issuer_id" in c for c in cases.values()), 24)
        self.assertEqual(sum(c.get("decision") == "keep" for c in cases.values()), 37)
        self.assertEqual(sum("proposal" in c for c in cases.values()), 40)
        self.assertEqual(sum("recapture_draft" in c for c in cases.values()), 2)
        for job, case in cases.items():
            with self.subTest(job=job):
                for sha in (job, case["packet_sha"], case["draft_sha"], case["review_sha"]):
                    self.assertRegex(sha, r"^[a-f0-9]{64}$")
                if "proposal" in case:
                    draft = review._manuscript_candidate(case["proposal"])
                    ids = {sid for p in draft["paragraphs"] for sid in p["source_ids"]}
                    self.assertEqual(ids, {"A", "B", "C"} if job.startswith("b153771ef671") else {"A"})
                    review._private_text_validation(draft, [{"id": sid, "capture_source": {}} for sid in ids])
                    self.assertTrue(case["public_note"].strip())

    def test_recapture_never_reuses_distributor_evidence_or_review(self):
        del self.case["decision"]
        self.case.update(issuer_decision="recapture", lead_url="https://kaupunki.fi/avajaiset",
                         recapture_draft=self.case.pop("proposal"))
        result = review.preflight(self.row, self.cases)
        self.assertNotIn("manuscript", result)
        self.assertNotIn("retained", result)
        self.assertIn("new_capture_required", result)
        for url in ("https://sttinfo.fi/tiedote/42", "https://yle.fi/a/123"):
            self.case["lead_url"] = url
            with self.assertRaises(ValueError):
                review.preflight(self.row, self.cases)


if __name__ == "__main__":
    unittest.main()
