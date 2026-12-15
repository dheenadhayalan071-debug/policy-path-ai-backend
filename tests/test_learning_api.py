import unittest
from datetime import date

from fastapi.testclient import TestClient

from main import app


class LearningApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_catalog_provides_stages_and_subjects(self):
        response = self.client.get("/exam/catalog")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["stages"], ["prelims", "mains", "interview"])
        self.assertIn("Polity", payload["subjects"])

    def test_roadmap_prioritizes_lower_scores_and_counts_user_date(self):
        target = date.today().replace(year=date.today().year + 1).isoformat()
        response = self.client.post("/diagnostic/submit", json={
            "scores": {"Polity": 40, "History": 80},
            "selected_subjects": ["Polity", "History"],
            "daily_study_minutes": 240,
            "target_dates": {"prelims": target},
        })
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["diagnostic"]["priority_subjects"][0], "Polity")
        self.assertGreater(payload["roadmap"]["week_one"][0]["weekly_hours"],
                           payload["roadmap"]["week_one"][1]["weekly_hours"])
        self.assertGreater(payload["countdowns"]["prelims"]["days_remaining"], 0)

    def test_invalid_scores_and_missing_selected_subject_scores_are_rejected(self):
        invalid = self.client.post("/roadmap", json={
            "scores": {"Polity": 101}, "selected_subjects": ["Polity"]
        })
        self.assertEqual(invalid.status_code, 422)
        missing = self.client.post("/roadmap", json={
            "scores": {"Polity": 50}, "selected_subjects": ["Polity", "History"]
        })
        self.assertEqual(missing.status_code, 422)

    def test_countdown_omits_unset_targets(self):
        response = self.client.get("/countdown")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["countdowns"], {
            "prelims": None, "mains": None, "interview": None
        })


if __name__ == "__main__":
    unittest.main()
