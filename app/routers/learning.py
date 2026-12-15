"""Deterministic UPSC planning endpoints: no AI call is needed for scoring or dates."""
from datetime import date
from typing import Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from app.auth.supabase_auth import AuthenticatedUser, require_authenticated_user
from app.middleware.rate_limit import limiter
from app.services import learning_store
from app.services.diagnostic_bank import QUESTIONS, public_question
from pydantic import BaseModel, Field, model_validator

router = APIRouter(tags=["UPSC learning plan"])

SUBJECTS = {
    "History": ["Ancient India", "Medieval India", "Modern India", "Art and Culture"],
    "Geography": ["Physical Geography", "Indian Geography", "World Geography", "Maps"],
    "Polity": ["Constitution", "Parliament", "Federalism", "Governance"],
    "Economy": ["Basics", "Growth and Inflation", "Budget and Taxation", "Banking"],
    "Environment": ["Ecology", "Biodiversity", "Climate Change", "Conventions"],
    "Science & Technology": ["Space", "Biotechnology", "Health", "Emerging Technology"],
    "Current Affairs": ["National", "International", "Economy", "Environment"],
    "CSAT": ["Comprehension", "Logical Reasoning", "Numeracy", "Data Interpretation"],
    "Essay": ["Idea generation", "Structure", "Arguments and examples", "Timed practice"],
    "Ethics": ["Foundations", "Thinkers", "Case studies", "Answer writing"],
    "GS answer writing": ["Directive words", "Introductions and conclusions", "Evidence", "Timed answers"],
}
STAGES = ("prelims", "mains", "interview")


class DiagnosticAnswers(BaseModel):
    answers: Dict[str, str] = Field(..., min_length=1, max_length=20)


class DiagnosticSubmission(BaseModel):
    scores: Dict[str, float] = Field(..., description="Subject scores as percentages")
    selected_subjects: List[str] = Field(..., min_length=1)
    daily_study_minutes: int = Field(240, ge=30, le=900)
    target_dates: Dict[str, Optional[date]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_inputs(self):
        unknown = set(self.selected_subjects) - set(SUBJECTS)
        if unknown:
            raise ValueError(f"Unknown subjects: {', '.join(sorted(unknown))}")
        if not self.scores:
            raise ValueError("At least one diagnostic score is required")
        if set(self.selected_subjects) - set(self.scores):
            raise ValueError("Provide a diagnostic score for every selected subject")
        if any(subject not in SUBJECTS or not 0 <= score <= 100 for subject, score in self.scores.items()):
            raise ValueError("Scores must use known subjects and be between 0 and 100")
        if set(self.target_dates) - set(STAGES):
            raise ValueError("target_dates keys must be prelims, mains, or interview")
        return self


@router.get("/exam/catalog")
@limiter.limit("60/minute")
def exam_catalog(request: Request):
    """Return the initial UPSC CSE subject map and exam stages."""
    return {"exam": "UPSC CSE", "stages": list(STAGES), "subjects": SUBJECTS,
            "flow": ["diagnostic", "personalized_roadmap", "weekly_review", "adaptive_revision"]}


@router.get("/diagnostic/questions")
@limiter.limit("20/minute")
def diagnostic_questions(request: Request, subjects: Optional[List[str]] = Query(default=None)):
    """Serve public diagnostic questions without exposing the answer key."""
    known = set(SUBJECTS)
    requested = set(subjects or known)
    unknown = requested - known
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown subjects: {', '.join(sorted(unknown))}")
    questions = [public_question(item) for item in QUESTIONS if item["subject"] in requested]
    return {"questions": questions, "count": len(questions),
            "note": "Starter diagnostic bank; not a complete or official UPSC assessment."}


@router.post("/diagnostic/answers")
@limiter.limit("20/minute")
def score_diagnostic(request: Request, payload: DiagnosticAnswers):
    """Score submitted answers server-side and reveal explanations after submission."""
    by_id = {item["id"]: item for item in QUESTIONS}
    unknown_ids = set(payload.answers) - set(by_id)
    if unknown_ids:
        raise HTTPException(status_code=422, detail="One or more question IDs are invalid.")
    if any(payload.answers[qid] not in by_id[qid]["options"] for qid in payload.answers):
        raise HTTPException(status_code=422, detail="Answers must exactly match an option for that question.")

    subject_totals: Dict[str, Dict[str, int]] = {}
    review = []
    for qid, question in by_id.items():
        if qid not in payload.answers:
            continue
        subject = question["subject"]
        tally = subject_totals.setdefault(subject, {"correct": 0, "attempted": 0})
        tally["attempted"] += 1
        selected = payload.answers[qid]
        correct = selected == question["answer"]
        tally["correct"] += int(correct)
        review.append({"question_id": qid, "subject": subject, "selected": selected,
                       "correct_answer": question["answer"], "is_correct": correct,
                       "explanation": question["explanation"]})

    # Denominator uses every question in the bank for selected subjects, so unanswered items count as not yet demonstrated.
    results = {}
    for subject, tally in subject_totals.items():
        total = sum(item["subject"] == subject for item in QUESTIONS)
        results[subject] = {**tally, "total": total,
                            "unanswered": total - tally["attempted"],
                            "score_percent": round(tally["correct"] / total * 100, 1)}
    return {"scores": results, "review": review,
            "overall_percent": round(sum(v["correct"] for v in results.values()) /
                                      sum(v["total"] for v in results.values()) * 100, 1),
            "scoring": "No negative marking in this practice diagnostic; unanswered questions count as not demonstrated."}


@router.post("/diagnostic/submit")
@limiter.limit("20/minute")
def submit_diagnostic(request: Request, payload: DiagnosticSubmission):
    """Turn a baseline diagnostic into an actionable, weakness-first plan."""
    return _create_plan(payload)


def _create_plan(payload: DiagnosticSubmission) -> dict:
    measured = {s: payload.scores[s] for s in payload.selected_subjects}
    ranked = sorted(measured, key=lambda s: measured[s])
    return {"diagnostic": {"scores": measured, "overall_percent": round(sum(measured.values()) / len(measured), 1),
                            "priority_subjects": ranked},
            "roadmap": _build_roadmap(ranked, measured, payload.daily_study_minutes),
            "countdowns": _countdowns(payload.target_dates),
            "adaptation_rule": "After each weekly check-in, replace scores with the latest results; weakest subjects receive the most study blocks. Re-test before changing phase."}


@router.post("/roadmap")
@limiter.limit("20/minute")
def create_roadmap(request: Request, payload: DiagnosticSubmission):
    """Recalculate the roadmap from the learner's latest performance."""
    return _create_plan(payload)


@router.post("/learning/plans")
@limiter.limit("20/minute")
async def save_learning_plan(
    request: Request,
    payload: DiagnosticSubmission,
    user: AuthenticatedUser = Depends(require_authenticated_user),
):
    """Persist a plan snapshot for an authenticated Supabase user."""
    plan = _create_plan(payload)
    row = await run_in_threadpool(learning_store.save_plan, user.user_id, plan)
    return {"id": row["id"], "created_at": row["created_at"], "plan": plan}


@router.get("/learning/plans")
@limiter.limit("60/minute")
async def list_learning_plans(
    request: Request,
    user: AuthenticatedUser = Depends(require_authenticated_user),
):
    return {"plans": await run_in_threadpool(learning_store.list_plans, user.user_id)}


@router.get("/learning/plans/{plan_id}")
@limiter.limit("60/minute")
async def get_learning_plan(
    request: Request,
    plan_id: UUID,
    user: AuthenticatedUser = Depends(require_authenticated_user),
):
    return await run_in_threadpool(learning_store.get_plan, user.user_id, str(plan_id))


@router.get("/countdown")
@limiter.limit("60/minute")
def countdown(request: Request, prelims: Optional[date] = None, mains: Optional[date] = None, interview: Optional[date] = None):
    """Countdown to dates supplied by the client; never assumes unannounced exam dates."""
    return {"countdowns": _countdowns(dict(zip(STAGES, (prelims, mains, interview)))),
            "note": "Dates are user-provided targets; verify official UPSC notifications before relying on exam dates."}


def _countdowns(target_dates):
    today = date.today()
    return {stage: ({"target_date": target.isoformat(), "days_remaining": (target - today).days,
                     "status": "upcoming" if target >= today else "passed"} if target else None)
            for stage, target in target_dates.items()}


def _build_roadmap(ranked, scores, daily_minutes):
    # More blocks go to lower scores; output stays deterministic and reproducible.
    blocks = []
    for subject in ranked:
        score = scores[subject]
        blocks.append({"subject": subject, "score": score,
                       "focus": SUBJECTS[subject],
                       "weekly_hours": round((100 - score + 10) / sum(110 - scores[s] for s in ranked) * daily_minutes * 7 / 60, 1),
                       "next_step": "Start with a short concept lesson, then 10 retrieval questions and one error-log review." if score < 60 else "Maintain with active recall, timed practice, and spaced revision."})
    return {"basis": "diagnostic performance", "daily_study_minutes": daily_minutes,
            "week_one": blocks, "weekly_loop": ["Learn one syllabus unit", "Practice retrieval", "Review mistakes", "Take a timed mini-test", "Rebalance next week's blocks"]}
