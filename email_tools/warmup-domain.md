# Resend Domain Warm-up Reference

This document captures what our team needs to know to warm up a new sending domain on Resend.

It is written as an operational reference for humans now and as source material for a future AI bot that will execute the warm-up plan.

## What is being warmed up

Resend's guidance is about warming up a **domain and/or IP reputation**, not a single mailbox address.

Changing the visible sender address can matter for consistency, but inbox providers mainly evaluate the sending pattern of the domain/IP and the quality of the recipient list.

## Goal

Increase sending volume gradually enough that inbox providers see a consistent, trustworthy pattern instead of a sudden spike.

According to Resend, the purpose of warm-up is to:

- progressively increase sending volume
- keep send patterns consistent
- avoid sudden spikes
- reduce greylisting and delivery throttling
- establish domain and IP reputation

## Resend's baseline guidance

Source: Resend warm-up guide.

### New domain

Use this as the baseline schedule for a brand new domain.

| Day | Messages per day | Messages per hour |
| --- | --- | --- |
| 1 | Up to 150 | — |
| 2 | Up to 250 | — |
| 3 | Up to 400 | — |
| 4 | Up to 700 | 50 max |
| 5 | Up to 1,000 | 75 max |
| 6 | Up to 1,500 | 100 max |
| 7 | Up to 2,000 | 150 max |

### Existing domain migrating to Resend

If we are moving an already-established sending domain to Resend, Resend's baseline is faster.

| Day | Messages per day | Messages per hour |
| --- | --- | --- |
| 1 | Up to 1,000 | 100 max |
| 2 | Up to 2,500 | 300 max |
| 3 | Up to 5,000 | 600 max |
| 4 | Up to 5,000 | 800 max |
| 5 | Up to 7,500 | 1,000 max |
| 6 | Up to 7,500 | 1,500 max |
| 7 | Up to 10,000 | 2,000 max |

### Monitoring thresholds during warm-up

Resend says to keep:

- **bounce rate below 4%**
- **spam rate below 0.08%**

If either metric rises, slow the plan down and investigate before increasing volume further.

Resend also says these numbers are a baseline and that their support team can help adapt the plan to a sender's needs.

### Dedicated IP note

Resend documents an automatic warm-up process for Dedicated IPs, but only after a sender has already established enough sending volume and works with support to get a Dedicated IP configured.

This document is focused on the practical warm-up process we need **before** that stage.

## What Resend supports directly

### Broadcast targeting

Resend Broadcasts can send a marketing email to a **segment**.

Important note:

- Resend's API docs now use **Segments**
- **Audiences are deprecated** in the API docs
- this repository still has older code using `audience_id`

### Scheduling

Resend Broadcasts support a single `scheduledAt` / `scheduled_at` value.

This means we can:

- create a draft broadcast
- send immediately
- schedule the broadcast to start at a specific time later

### API usage limits

Resend documents a default API rate limit of **5 requests per second per team**.

This is an API request limit only. It is **not** the same thing as a delivery pacing control like "50 emails per hour."

## What Resend does not appear to support directly

Based on the public docs reviewed, Resend does **not** expose a documented broadcast control for:

- automatically ramping one list over multiple days
- sending the first N recipients on day 1, the next N recipients on day 2, and so on
- spreading one broadcast evenly across a full day
- hard-capping a broadcast at a specific hourly delivery rate

In practice, Resend lets us choose **who** to send to and **when the send starts**, but not a documented "deliver no faster than X/hour" control for Broadcasts.

## What this means operationally

If we need a warm-up plan like:

- day 1: 50 people
- day 2: 100 people
- day 3: 200 people
- day 4: 300 people
- day 5: remaining recipients

we should assume that **our system must orchestrate that plan**.

## Recommended execution model on Resend

### Keep one master contact set

Do not split the business into multiple permanent master lists unless there is a separate business reason to do so.

Instead, keep one main pool of contacts and create temporary warm-up cohorts.

### Use segments or cohorts for each warm-up batch

For example:

- `warmup-day-01`
- `warmup-day-02`
- `warmup-day-03`
- `warmup-day-04`
- `warmup-day-05`

Each cohort should contain only the contacts intended for that day.

### Create one broadcast per cohort/day

Each day's send should be a separate broadcast with its own:

- segment
- schedule
- send volume
- status tracking

This gives us control over daily ramp volume, even though it does not guarantee exact intra-day pacing.

## Important limitation: hourly pacing is still our responsibility

Resend's warm-up guide includes hourly maximums, but the public Broadcast API docs do not show a setting that enforces those hourly maximums for us.

So if we care about rules like:

- no more than 50 emails in any hour
- spread 100 emails over a full 24-hour window
- trickle out messages slowly to protect reputation

we should assume we must implement that logic ourselves.

## Two ways to execute warm-up on Resend

### Option A: Daily cohort broadcasts

Use Broadcasts, but split recipients into daily groups.

Pros:

- simple
- uses Resend's marketing tooling directly
- easy for a human team to review

Cons:

- only controls daily total, not exact hourly pace
- once a broadcast starts, Resend controls actual delivery cadence

### Option B: Bot-controlled trickle sending

Use our own bot or queue to send smaller controlled batches throughout the day.

Pros:

- strongest control over send pace
- can actually honor hourly caps
- can pause automatically if bounce or spam signals worsen

Cons:

- more engineering work
- more state tracking required
- bot must manage progress, retries, and suppression behavior carefully

For strict warm-up requirements, this is the safer long-term model.

## Recommended responsibilities for the future AI bot

The AI bot should be responsible for orchestration, not just calling a single send endpoint.

### Inputs the bot should accept

- sender domain
- sender address
- target recipient pool
- start date
- warm-up schedule by day
- optional hourly cap per day
- content/template reference
- whether the send is a broadcast-style send or a trickle send

### Planning responsibilities

The bot should:

- calculate daily send caps from the chosen schedule
- assign recipients to the correct day/cohort
- avoid reusing recipients already sent during the current warm-up run
- preserve a stable sender identity during warm-up
- prefer the highest-engagement and cleanest recipients earliest in the plan

### Execution responsibilities

The bot should:

- create the segment or cohort for each batch
- create and schedule the corresponding Resend broadcast, or send smaller batches directly if we implement trickle sending
- record broadcast IDs and scheduled times
- track which recipients were assigned to which day
- prevent duplicate sends caused by retries or reruns

### Safety responsibilities

The bot should:

- stop increasing volume when bounce rate exceeds 4%
- stop increasing volume when spam rate exceeds 0.08%
- support pausing the plan manually
- support slowing the schedule down without reshuffling recipients unpredictably
- log enough detail for a human to audit what was sent and why

## Audience and recipient quality guidance

Warm-up quality matters as much as warm-up volume.

During the earliest days, prefer recipients who are:

- recently engaged
- known-good addresses
- low bounce risk
- likely to open or positively interact

Avoid using cold, stale, or low-confidence lists during the first days of a new-domain warm-up.

## Current repository implications

This repository currently includes `send_to_audience_direct.py`, which:

- uses Resend Broadcasts
- accepts a single `--scheduled-at` value
- uses older `audience_id` terminology

That script is useful for one-off scheduled sends, but it is **not** a full warm-up orchestrator.

A future implementation will likely need either:

1. a higher-level controller that creates multiple segments and broadcasts, or
2. a separate paced sender that intentionally trickles email over time

## Open implementation decisions for the later `plan.md`

The later implementation plan should decide:

- whether warm-up is broadcast-based or trickle-based
- where recipient cohort assignment is stored
- how the bot records send state across reruns
- how bounce/spam metrics are collected and checked before the next ramp step
- whether we keep using older audience-based code or migrate fully to segments
- what approval step is required before each day's send starts

## Working assumptions for now

Until proven otherwise by updated Resend docs or support guidance, we should assume:

1. Resend does **not** automatically ramp a single list across days for us.
2. Resend does **not** provide a documented per-broadcast hourly pacing guarantee.
3. If we need exact hourly control, we must implement it ourselves.
4. Segments/cohorts are the correct unit for daily warm-up control on Resend.

## Source documents reviewed

- Resend warm-up guide: `https://resend.com/docs/knowledge-base/warming-up`
- Resend Broadcasts create API: `https://resend.com/docs/api-reference/broadcasts/create-broadcast`
- Resend usage limits: `https://resend.com/docs/api-reference/rate-limit`
- Resend segment APIs: `https://resend.com/docs/api-reference/segments/create-segment`
- Resend contact-to-segment API: `https://resend.com/docs/api-reference/contacts/add-contact-to-segment`
