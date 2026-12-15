"""Small Supabase-backed store for learner-owned roadmap snapshots."""
from functools import lru_cache
from typing import Any, Optional

from fastapi import HTTPException
from supabase import Client, create_client

from app.config import settings


@lru_cache(maxsize=1)
def _client() -> Optional[Client]:
    # A service-role key is kept server-side only. Endpoints must validate the
    # caller and include their verified user_id in every table operation.
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        return None
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)


def _require_store() -> Client:
    client = _client()
    if client is None:
        raise HTTPException(status_code=503, detail="Learning progress storage is not configured.")
    return client


def save_plan(user_id: str, plan: dict[str, Any]) -> dict[str, Any]:
    response = _require_store().table("learning_plan_snapshots").insert({
        "user_id": user_id,
        "plan": plan,
    }).execute()
    rows = response.data or []
    if not rows:
        raise HTTPException(status_code=502, detail="Could not save the learning plan.")
    return rows[0]


def list_plans(user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    response = (_require_store().table("learning_plan_snapshots")
                .select("id, created_at, plan")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .limit(limit).execute())
    return response.data or []


def get_plan(user_id: str, plan_id: str) -> dict[str, Any]:
    response = (_require_store().table("learning_plan_snapshots")
                .select("id, created_at, plan")
                .eq("user_id", user_id).eq("id", plan_id).limit(1).execute())
    rows = response.data or []
    if not rows:
        raise HTTPException(status_code=404, detail="Learning plan not found.")
    return rows[0]
