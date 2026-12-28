# R4 HCP Handover Standard Operating Procedure (SOP)

> **Scope:** Independent portfolio simulation template for managing continuity of **R4 (top 20% opportunity)** Healthcare Professionals (HCPs) during rep attrition, temporary vacancy, team redeployment (e.g., Vertex carve-out), and new-joiner onboarding.  
> All timelines, SLA days, and team names (`PAIN-1`, `OTC-1`, `OTC GEN`, `Vertex`) are **adjustable demo assumptions**, not policies of any real pharmaceutical company.

---

## 1. Triggers

This SOP activates whenever an active `R4` HCP–team pair experiences any of the following events:

1. **Vacancy / Resignation (`RESIGNATION`, `TEMPORARY_VACANCY`):** Primary rep exits, goes on extended leave (> 10 working days), or is marked inactive.
2. **Redeployment / Carve-out (`VERTEX_REDEPLOYMENT`, `BOUNDARY_CHANGE`):** Rep or HCP transfers between teams or territories.
3. **New Joiner Transition (`NEW_JOINER`):** Interim owner hands R4 relationships back to a newly hired rep completing ramp-up.

---

## 2. Roles & Responsibilities

| Role | Responsibility |
|---|---|
| **Accountable Manager (District/Area Manager)** | Triggers handover record, assigns temporary cover or permanent owner, enforces SLA dates, resolves escalations, signs off closure. |
| **Outgoing Rep** *(when available)* | Completes brief HCP status note (last contact, open commitments, preferred channel/time, clinical interests) and executes warm introduction call/email where feasible. |
| **Temporary Cover Rep** | Maintains minimum R4 touch cadence during vacancy gap; logs coverage visits separately from primary ownership history; hands notes to incoming owner. |
| **Incoming Primary Rep** | Acknowledges receipt of R4 account list, reviews prior interaction history, conducts first visit within SLA, logs outcome, and closes handover. |
| **SFE Analytics / Ops** | Updates dated assignment ledger (`effective_from`, `effective_to`), preserves immutable history, and flags overdue or censored items in the dashboard. |

---

## 3. Handling an Absent Outgoing Rep

When the outgoing rep is unavailable (immediate resignation, medical leave, or unscheduled departure):
- Skip outgoing-rep sign-off and mark `outgoing_status = "ABSENT_UNAVAILABLE"`.
- Accountable Manager builds the **baseline dossier** directly from historical call logs (`last_contact_date`, visit cadence, product focus, conversion history).
- Assign **temporary cover** within `T+2` business days so zero-coverage days are minimized.
- Escalate any R4 HCP with `> 30` days since last contact as **Priority 1**.

---

## 4. Configurable Sample Timeline

All offsets are business days relative to the **Effective Change Date (`T0`)** and can be adjusted in `config.py` / Scenario Builder.

| Milestone | Default SLA | Owner | Action |
|---|---:|---|---|
| **Trigger & Dossier Lock** | `T0` (Day 0) | Accountable Manager | Freeze outgoing baseline list of impacted R4 HCP–team pairs; generate checklist. |
| **Temporary Cover Assignment** | `T0 + 2` days | Accountable Manager | If permanent owner is not active on `T0`, assign eligible temporary cover. |
| **Outgoing Briefing** *(if available)* | `T0 + 3` days | Outgoing Rep | Submit HCP continuity summary (or record `ABSENT_UNAVAILABLE`). |
| **Incoming Acknowledgment** | `T0 + 5` days | Incoming Rep | Confirm receipt of assigned R4 list, review notes, and schedule first visits. |
| **First Visit Due** | `T0 + 20` days | Incoming Rep | Complete documented first contact/visit with the new primary owner. |
| **Manager QA & Closure** | `T0 + 25` days | Accountable Manager | Verify visit logged, status set to `CLOSED`, audit timestamp recorded. |

---

## 5. Handover Status Lifecycle

`PENDING` → `ACKNOWLEDGED` → `IN_PROGRESS` → `FIRST_VISIT_DONE` → `CLOSED`  
Exceptions: `OVERDUE` (past `next_visit_due` or SLA without closure), `CENSORED` (evaluation window ended before first visit occurred — reported separately in continuity metrics).

---

## 6. Escalation Path

| Level | Condition | Action |
|---|---|---|
| **Level 1 — Warning** | Incoming acknowledgment overdue by `> 2` business days | Automated reminder to Incoming Rep and District Manager. |
| **Level 2 — At Risk** | First visit overdue by `> 5` business days OR R4 uncovered `> 15` days | Manager intervention; re-assign temporary cover or adjust territory workload. |
| **Level 3 — Critical** | R4 uncovered `> 30` days OR repeat ownership switch (`>= 2` moves in window) | Regional Manager review; lock HCP relationship for next planning cycle. |

---

## 7. Required Checklist Fields (Generated per Scenario)

Every exported handover CSV (`GET /scenarios/{id}/handovers`) contains:
- `scenario_id`, `handover_id`
- `hcp_id` (pseudonymous ID only — no raw names)
- `team_id`, `r_tier`
- `previous_owner_id`, `new_owner_id`, `temp_cover_id`
- `change_reason`, `outgoing_available`
- `last_contact_date`, `effective_date`, `acknowledgment_due_date`, `next_visit_due_date`, `closure_due_date`
- `first_visit_date` *(nullable; censored if after window end)*
- `handover_status`, `overdue_flag`, `escalation_level`
- `created_at`, `updated_at` (ISO audit timestamps)

---

## 8. Closure & Audit Criteria

A handover may be marked `CLOSED` only when:
1. Active primary owner is recorded in the dated assignment ledger with no overlap against another active primary owner in the same team.
2. Incoming rep acknowledgment timestamp is recorded.
3. First visit (or documented outreach attempt + rescheduled date approved by manager) is logged.
4. No open Level 3 escalation remains unresolved.

