import unittest
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.middleware.rate_limit import limiter
from main import app


class LearningApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_all_routers_share_the_application_rate_limiter(self):
        self.assertIs(app.state.limiter, limiter)

    def test_catalog_provides_stages_and_subjects(self):
        response = self.client.get("/exam/catalog")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["stages"], ["prelims", "mains", "interview"])
        self.assertIn("Polity", payload["subjects"])

    def test_roadmap_prioritizes_lower_scores_and_counts_user_date(self):
        target = (date.today() + timedelta(days=365)).isoformat()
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

    def test_diagnostic_hides_answers_until_scored(self):
        questions = self.client.get("/diagnostic/questions", params={"subjects": "Polity"})
        self.assertEqual(questions.status_code, 200)
        body = questions.json()
        self.assertEqual(body["count"], 2)
        self.assertNotIn("answer", body["questions"][0])
        q = body["questions"][0]
        result = self.client.post("/diagnostic/answers", json={"answers": {q["id"]: "Article 14"}})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["scores"]["Polity"]["score_percent"], 50.0)
        self.assertIn("correct_answer", result.json()["review"][0])

    def test_diagnostic_rejects_invalid_question_and_choice(self):
        self.assertEqual(self.client.post("/diagnostic/answers", json={
            "answers": {"made-up": "x"}
        }).status_code, 422)
        self.assertEqual(self.client.post("/diagnostic/answers", json={
            "answers": {"polity-01": "not an option"}
        }).status_code, 422)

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

    def test_saved_plan_routes_require_authentication(self):
        self.assertEqual(self.client.get("/learning/plans").status_code, 401)
        self.assertEqual(self.client.post("/learning/plans", json={
            "scores": {"Polity": 55}, "selected_subjects": ["Polity"]
        }).status_code, 401)


if __name__ == "__main__":
    unittest.main()
