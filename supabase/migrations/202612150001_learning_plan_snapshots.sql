-- Persist immutable roadmap revisions so learners can review or undo plan changes.
-- Apply with the Supabase CLI or SQL editor before enabling /learning/plans.
create table if not exists public.learning_plan_snapshots (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  plan jsonb not null,
  created_at timestamptz not null default now()
);

create index if not exists learning_plan_snapshots_user_created_idx
  on public.learning_plan_snapshots (user_id, created_at desc);

alter table public.learning_plan_snapshots enable row level security;

-- Browser clients may read their own snapshots. Writes are performed by the API
-- after verifying the Supabase bearer token; service-role credentials stay server-side.
drop policy if exists "Users can read own learning plans" on public.learning_plan_snapshots;
create policy "Users can read own learning plans"
  on public.learning_plan_snapshots for select
  to authenticated
  using (auth.uid() = user_id);

-- No anon/public policies. Service role is used only on the trusted backend.
