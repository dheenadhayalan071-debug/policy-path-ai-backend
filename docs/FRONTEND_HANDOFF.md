# PolicyPath frontend handoff: UPSC diagnostic → adaptive study plan

## Backend currently available

The current repository is an API only; it does not contain the learner-facing website. The following endpoints are live in this branch:

- `GET /exam/catalog` — exam stages, subjects and starter flow.
- `GET /diagnostic/questions?subjects=Polity&subjects=CSAT` — serves questions without exposing answer keys.
- `POST /diagnostic/answers` — scores question IDs and selected options on the server; reveals review/explanations after submission. Convert `scores[subject].score_percent` into the `scores` map expected by `/diagnostic/submit`, and pass those subject names as `selected_subjects`.
- `POST /diagnostic/submit` — validates subject scores and returns a first roadmap.
- `POST /roadmap` — same contract as diagnostic submission; call with refreshed scores after a check-in to recalculate.
- `GET /countdown?prelims=YYYY-MM-DD&mains=YYYY-MM-DD&interview=YYYY-MM-DD` — calculates target countdowns. All query parameters are optional.
- `POST /learning/plans` — authenticated endpoint that calculates and stores an immutable roadmap snapshot.
- `GET /learning/plans` — authenticated user's latest 20 snapshots.
- `GET /learning/plans/{uuid}` — fetch one snapshot, scoped to the authenticated user.

Persisted plan endpoints require a valid Supabase bearer token, the `SUPABASE_SERVICE_ROLE_KEY` configured **only on the server**, and the SQL migration `supabase/migrations/202612150001_learning_plan_snapshots.sql` applied. Without storage configured, writes fail with 503. Keep browser reads/writes through the API; never expose the service-role key.

All responses are JSON. For `/diagnostic/submit` and `/roadmap`, send:

```json
{
  "scores": {"Polity": 42, "History": 68, "CSAT": 55},
  "selected_subjects": ["Polity", "History", "CSAT"],
  "daily_study_minutes": 240,
  "target_dates": {
    "prelims": "2027-05-01",
    "mains": null,
    "interview": null
  }
}
```

`selected_subjects` must be a non-empty list of catalog subject names; each selected subject needs a score from 0 through 100. Study minutes must be 30–900. Dates can be omitted/null. Invalid bodies return HTTP 422. `GET /exam/catalog` is the source of truth for subject names. For date targets, present them as learner-set targets unless separately verified against an official UPSC notification.

Example response shape:

```json
{
  "diagnostic": {
    "scores": {"Polity": 42, "History": 68, "CSAT": 55},
    "overall_percent": 55.0,
    "priority_subjects": ["Polity", "CSAT", "History"]
  },
  "roadmap": {
    "basis": "diagnostic performance",
    "daily_study_minutes": 240,
    "week_one": [
      {"subject": "Polity", "score": 42, "focus": ["Constitution", "Parliament", "Federalism", "Governance"], "weekly_hours": 9.0, "next_step": "Start with a short concept lesson, then 10 retrieval questions and one error-log review."}
    ],
    "weekly_loop": ["Learn one syllabus unit", "Practice retrieval", "Review mistakes", "Take a timed mini-test", "Rebalance next week's blocks"]
  },
  "countdowns": {"prelims": {"target_date": "2027-05-01", "days_remaining": 137, "status": "upcoming"}, "mains": null, "interview": null},
  "adaptation_rule": "..."
}
```

The exact countdown number naturally depends on the current date; render the returned number rather than calculating a second, potentially inconsistent value in the browser.

## Recommended learner experience

### 1. Onboarding and plan setup
- Ask exam track (initially UPSC CSE), target attempt/year, language, daily/weekly availability, current preparation stage, and optional learner target dates for Prelims, Mains, and Interview.
- Explain the diagnostic is a baseline, not a pass/fail label; permit a guest trial and offer sign-in to sync progress.
- Fetch `/exam/catalog` and show the server-provided stage/subject list rather than hard-coding divergent labels.

### 2. Diagnostic-first entry
- Start with a short, balanced diagnostic; let users select subjects they are taking and optionally include CSAT. Show question progress, save-and-resume locally, and accessible keyboard controls.
- Avoid revealing answers until the learner submits. After submission, map correct/incorrect/skip to per-subject percentages and submit those to `/diagnostic/submit`.
- The backend now includes a small 20-item starter bank across the listed subjects and scores submitted options server-side. It is a functional prototype bank, not a complete or formally validated UPSC assessment; review, license/source, expand, and version the question bank with subject-matter experts before using it for high-stakes guidance. The current result endpoint does not save answer-level attempts; the frontend should preserve the result locally or a future API/migration should persist attempts.

### 3. Roadmap dashboard (the core landing page)
- Put the top three countdown cards (Prelims, Mains, Interview) near the top, with target-date edit controls and clear “personal target” labels. For dates not set, show “Set a target date”; do not imply an official date.
- Show overall baseline and subject-level strengths/weaknesses; use both labels and icons/colors so status is not communicated by color alone.
- Render roadmap `week_one` as a ranked checklist with subject, focus units, recommended weekly hours, and next step. Explain why a subject is prioritized using its diagnostic score.
- Show daily available minutes and a weekly loop. Offer a realistic “today” schedule derived from weekly hours and selected availability; do not schedule more than the learner said they can study.
- Prominent actions: Start today’s session, Continue diagnostic/practice, Edit availability, Retake weekly check-in.

### 4. Learning and adaptive loop
- A session should combine a small concept unit, active-recall questions, answer explanations, and an error log. Track completion separately from mastery.
- Weekly check-in collects new subject scores; call `/roadmap` with the updated scores, selected subjects, availability, and dates. Replace the plan only after confirmation and retain a visible “plan updated” summary.
- For signed-in users, save a plan via `POST /learning/plans`; list and retrieve snapshots via `GET /learning/plans` and `GET /learning/plans/{uuid}`. These snapshots are immutable so the UI can show plan history and support reverting by reselecting an earlier snapshot.
- The plan snapshot API does not yet persist profile preferences, answers, daily session completion, or mastery. Store those separately with Supabase RLS or add dedicated endpoints before promising complete cross-device progress. Guests can keep a limited local draft. Never store service-role credentials in browser code.

### 5. States, quality and accessibility
- Handle loading, no target date, empty diagnostic, API validation (422), rate limits (429), offline/retry, and AI unavailable states without losing answers.
- Mobile-first layout; responsive timeline/cards; use semantic headings, visible focus, screen-reader labels, adequate contrast, reduced-motion support, and localized date/number formatting.
- Countdown must update at least daily and avoid negative “days remaining” wording; for a passed target show “date passed” and allow editing.
- Add analytics only with consent; never send essay/answer content or auth tokens to analytics.

## Current honest product rating (this branch/repository)

| Area | Score / 10 | Why |
|---|---:|---|
| API foundation / maintainability | 6 | FastAPI setup and schemas exist; learning routes are modular, but legacy app code has overlapping AI/service implementations and no automated CI suite. |
| Diagnostic experience | 5 | A small starter question set and server-side scoring exist, but it is not a complete/vetted assessment bank and attempts are not persisted. |
| Roadmap personalization | 4 | Deterministic weakness-weighted plan is a useful prototype, but not yet an AI-generated or evidence-rich timetable and it does not retain weekly performance. |
| Countdown | 5 | Correct date arithmetic for provided target dates; official date ingestion/verification and stored profile targets are not implemented. |
| Persistence / personalization | 2 | No durable learning plan or progress endpoints; auth fallback allows guests. |
| Testing / release confidence | 5 | Smoke tests were run during implementation; this repo currently has no committed comprehensive automated tests or CI gate. |
| Security / operations | 5 | CORS, rate limiting on `/ask`, and optional Sentry exist; learning APIs are not rate-limited and health exposes configuration booleans. |
| Overall platform from this backend alone | **4/10** | This is a backend foundation, not a complete learner product. A “10/10” claim requires a frontend, persisted progress, verified content, tests, and production validation. |

## What gets it closer to 10/10

1. Build the dashboard and assessment flow described above in the frontend repository.
2. Agree on diagnostic question count, question sourcing/licensing, scoring rules (including negative marking), subject coverage, and language before building a bank.
3. Add backend contracts for question delivery, answer submission, weekly check-ins, plan persistence/versioning, and user-owned progress, protected by Supabase RLS/auth.
4. Add official exam-date source/review process; distinguish notified dates from personal targets and display last-verified date/source.
5. Add automated unit/API tests, CI, rate limiting for new endpoints, API versioning, error contract, and production monitoring.
6. Validate the product with UPSC mentors and learners; measure diagnostic completion, week-one adherence, learning gain, and retention rather than relying on a numeric rating alone.
