# Warm-up follow-up plan v1

## Goal

Modify the warm-up system so that:

1. Each recipient gets the warm-up newsletter **once** before any recipient is reused.
2. When the fresh recipient pool is exhausted, the run **does not stop**.
3. The campaign continues on the existing warm-up schedule and fills later days by reusing previously mailed recipients.
4. For the current Resend 57,000/day guide, that means if exhaustion happens during day 13, the next day still targets **day 14 volume (24,000/day)**, then day 15, day 16, and day 17.
5. Existing safety behavior must remain intact:
   - pause on unhealthy bounce rate
   - pause on unhealthy complaint rate
   - suppression/unsubscribe handling
   - no duplicate sends on the same planned day

## Current behavior

Today the system assigns recipients with a strict one-recipient-per-run rule.

Relevant current implementation details:

- `warmup_assignments` has `UNIQUE(run_id, recipient_id)` in `email_tools/warmup/db.py`
- `WarmupDatabase.get_unassigned_recipients(run_id, ...)` only returns recipients never assigned in that run
- `WarmupService.sync_assignments(...)` fills each day only from that unassigned pool
- once the pool is exhausted, later days are underfilled or empty

This is why a 50,000-recipient list runs out before the 17-day schedule completes.

## 50,000-recipient example

Using the current exact Resend 57,000/day schedule:

| Day | Daily cap | Cumulative |
| --- | ---: | ---: |
| 1 | 150 | 150 |
| 2 | 250 | 400 |
| 3 | 400 | 800 |
| 4 | 700 | 1,500 |
| 5 | 1,000 | 2,500 |
| 6 | 1,500 | 4,000 |
| 7 | 2,000 | 6,000 |
| 8 | 2,800 | 8,800 |
| 9 | 4,000 | 12,800 |
| 10 | 6,000 | 18,800 |
| 11 | 8,500 | 27,300 |
| 12 | 12,000 | 39,300 |
| 13 | 17,000 | 56,300 |

With 50,000 available recipients:

- end of day 12: **39,300 sent**
- fresh recipients left for day 13: **10,700**
- day 13 cannot fully hit 17,000 using first-touch sends only

Desired new behavior:

- day 13 sends **10,700 first-touch** recipients
- if same-day reuse is allowed, the remaining **6,300** can come from previously mailed recipients
- if same-day reuse is not allowed, then day 13 remains partial and **day 14 resumes at 24,000/day** using reusable recipients

## Recommended product rule

For simplicity and to match the user intent, use this rule:

### Rule set

1. **Phase 1: first-touch phase**
   - always prefer recipients who have never been sent in this run
   - continue until no fresh recipients remain

2. **Phase 2: reuse phase**
   - once fresh recipients are exhausted, continue the warm-up schedule without resetting day numbers
   - fill remaining capacity from recipients already sent in this run
   - continue with the schedule's next day cap (`24,000`, `34,000`, `48,000`, `57,000`, etc.)

3. **No same-day duplicate send**
   - a recipient should never receive the same warm-up run more than once on the same planned day

4. **Respect suppression and safety state**
   - unsubscribed, bounced, complained, and suppressed recipients must remain ineligible
   - pause logic for bounce/complaint thresholds must remain unchanged

### Suggested interpretation for day 13

Use this policy unless product says otherwise:

- **do not backfill day 13 with reuse once first-touch recipients run out during that day**
- mark day 13 as partially filled
- start reuse on **day 14** at the scheduled cap of **24,000/day**

Reasoning:

- it keeps the behavior easy to explain
- it preserves the meaning of "everyone gets one first-touch before reuse begins"
- it avoids mixing first-touch and reuse traffic on the same planned day

## Proposed implementation approach

### 1. Add explicit assignment mode/state

Introduce the concept of assignment source/mode:

- `first_touch`
- `reuse`

Suggested schema additions to `warmup_assignments`:

- `assignment_mode TEXT NOT NULL DEFAULT 'first_touch'`
- optional: `source_sent_assignment_id` or `reuse_sequence`

Suggested schema addition to `warmup_runs`:

- `fresh_pool_exhausted_on DATE NULL`
- optional: `reuse_started_on DATE NULL`

These fields are not strictly required, but they make status/reporting/testing much easier.

### 2. Relax the current uniqueness rule

Current rule:

- `UNIQUE(run_id, recipient_id)`

This prevents reuse entirely. Replace it with a uniqueness rule that still blocks duplicate sends for the same day but allows future-day reuse.

Recommended replacement:

- `UNIQUE(run_id, recipient_id, planned_date)`

That preserves:

- no duplicate assignment for the same recipient on the same day

while allowing:

- one assignment on day 5 and another on day 14 for the same recipient

Migration work will be needed in both:

- SQLite bootstrap/migration path in `email_tools/warmup/db.py`
- Postgres schema file in `email_tools/warmup/migration.sql`

### 3. Add DB query helpers for reuse candidates

New helpers likely needed in `WarmupDatabase`:

- `get_fresh_recipients(run_id, limit)`
  - equivalent to today's `get_unassigned_recipients`
- `get_reuse_candidates(run_id, planned_date, limit, min_days_since_last_send=1)`
  - returns previously sent, unsuppressed recipients
  - excludes anyone already assigned on `planned_date`
  - orders by oldest previous send first
  - ties can be broken randomly or by recipient id

Recommended eligibility for reuse candidates:

- recipient is not suppressed
- recipient has at least one successful `sent` assignment in this run
- recipient is not already assigned for the target `planned_date`
- recipient's most recent send is before the target day
- optional but recommended: at least `N` days since last send

## 4. Change assignment sync into a two-phase planner

Modify `WarmupService.sync_assignments(...)` so that each scheduled day is filled in order using this algorithm:

### For each warm-up day

1. update pending template metadata as today
2. compute `needed = daily_cap - existing_count`
3. try to fill from fresh recipients first
4. if no fresh recipients remain:
   - persist `fresh_pool_exhausted_on` if not already set
   - if target day is **after** the exhaustion day, fill the remaining slots from reuse candidates
   - if target day is the exhaustion day and product keeps the simpler rule above, stop filling that day and move on

This keeps the existing schedule intact and avoids resetting the ramp.

## 5. Keep orchestration/send logic mostly unchanged

`WarmupService.orchestrate(...)` can likely remain mostly the same because it already:

- reserves assignments for the current planned date
- respects daily/hourly caps
- sends by assignment rows

Main changes should stay in planning/assignment generation rather than the send loop.

## 6. Status and dry-run output

Update output so operators can see when the run has transitioned into reuse mode.

Suggested new response fields:

- `fresh_recipients_remaining`
- `reuse_phase_started`
- `fresh_pool_exhausted_on`
- `assignment_counts_by_mode`
- maybe `projected_first_touch_completion_day`

This should be added where helpful in:

- `dry_run_plan(...)`
- `sync_assignments(...)`
- `status_report(...)`

## 7. Tests to add

Add focused tests in `email_tools/warmup/test_warmup.py` for:

1. **fresh-only behavior remains unchanged before exhaustion**
   - days 1–12 still assign unique recipients only

2. **pool exhaustion is detected correctly**
   - 50,000-recipient fixture exhausts fresh recipients on day 13

3. **day 13 partial behavior**
   - if product keeps the recommended rule, day 13 stops after fresh recipients run out

4. **day 14 starts reuse at 24,000/day**
   - schedule day number does not reset
   - assignments are created in `reuse` mode

5. **same-day duplicates are impossible**
   - even in reuse mode, a recipient appears at most once for a given `planned_date`

6. **suppressed recipients never re-enter via reuse**
   - bounced/complained/unsubscribed recipients remain excluded

7. **health fail-safes still pause runs**
   - existing complaint/bounce pause tests should still pass unchanged

## 8. Rollout / migration notes

Because assignment uniqueness is changing, this is not just a pure service-layer change.

The next agent should be careful about existing live data:

- existing runs created under `UNIQUE(run_id, recipient_id)` will still work
- DB migration must safely replace or supplement the uniqueness/index behavior
- if changing SQLite constraints is awkward, a pragmatic approach may be:
  - create a new table definition for fresh databases
  - for existing SQLite DBs, create a new table, copy data, drop old table, rename new table
- Postgres migration should be explicit about dropping the old unique constraint and creating the new one

## 9. Open product decisions to confirm before coding

The next agent should confirm these before implementation:

1. **Can reuse begin mid-day on the exhaustion day?**
   - recommended answer: **no**
   - preferred behavior: day 13 stays partial, reuse starts day 14

2. **Minimum gap before reusing a recipient?**
   - recommended answer: at least **1 calendar day**, preferably more if product wants a stricter cadence

3. **Reuse ordering policy?**
   - recommended answer: oldest previous send first, with deterministic tie-breaker

4. **Should day-13 partial sends count as the exhaustion trigger for all later days?**
   - recommended answer: **yes**

## 10. Recommended implementation order for the next agent

1. add/adjust schema for reusable assignments
2. add DB helpers for fresh vs reuse candidate selection
3. update `sync_assignments(...)` to support first-touch then reuse
4. expose reuse/exhaustion info in status/dry-run output
5. add regression tests for exhaustion and reuse-phase scheduling
6. run the warm-up test suite

## Expected end-state behavior

For a 50,000-recipient run on the 17-day Resend schedule:

- days 1–12: all sends are first-touch
- day 13: first-touch pool is exhausted
- day 14: run continues at **24,000/day** using reusable recipients
- day 15: **34,000/day**
- day 16: **48,000/day**
- day 17: **57,000/day**

That preserves the schedule ramp while honoring the rule that every recipient gets the newsletter once before reuse begins.
