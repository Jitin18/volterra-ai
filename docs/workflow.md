# Workflow

Defined in `backend/app/graph/workflow.py`; executed by `backend/app/graph/runner.py`.

```mermaid
flowchart TD
  S([START]) --> I[rfp_intake] --> E[requirement_extraction] --> R{{requirements_review}}
  R -- re_extract --> E
  R -- approve --> B[blueprint_matching] --> C[candidate_configuration] --> SEL{{configuration_selection}}
  SEL --> V[compliance_validation]
  V -- "FAIL & revisions < max" --> C
  V -- "REVIEW, or FAIL with revisions exhausted" --> CR{{compliance_review}}
  V -- PASS --> P[pricing]
  CR -- revise --> C
  CR -- approve --> P
  CR -- reject --> X([END])
  P --> Q[quote_generation] --> CA{{commercial_approval}}
  CA -- request_changes --> P
  CA -- approve --> G[proposal_generation] --> PR{{proposal_release}}
  CA -- reject --> X
  PR -- regenerate --> G
  PR -- approve / reject --> X
```

`{{ }}` nodes call `interrupt()`. The graph state is checkpointed after every node by `SqliteSaver`, keyed by
`thread_id = workflow_id`.

## Execution model
- `POST /api/workflows` creates a `workflow_executions` row (idempotent on `idempotency_key`) and runs the graph on a
  background thread until the first interrupt.
- `POST /api/workflows/{id}/resume` validates the payload against the pending checkpoint
  (`human.validate_resume`) and then calls `graph.invoke(Command(resume=payload))`. Completed nodes are not re-run;
  a new `WorkflowRunner` pointing at the same checkpoint file can resume after a process restart (covered by a test).
- A per-workflow lock prevents concurrent execution (409 on conflict).
- If a node raises, the workflow is marked `failed` and the state stays at the last durable checkpoint;
  `POST /api/workflows/{id}/retry` re-invokes from there.

## Human checkpoints and guards
| Checkpoint | Decisions | Guards |
|---|---|---|
| `requirements_review` | approve, re_extract | Edits via `PATCH /requirements/{id}` only while paused here; edits are audited |
| `configuration_selection` | select (per-site map or strategy) | Selected IDs must be active options for that site |
| `compliance_review` | approve, revise, reject | Approve requires `acknowledge_review_items`; impossible when status is FAIL |
| `commercial_approval` | approve(quote_id), request_changes, reject | Quote must belong to the workflow and be Draft/Submitted; >10% discount requires `commercial_manager` |
| `proposal_release` | approve, regenerate, reject | Approve blocked if any consistency check failed |

## Idempotency
- Workflow creation: `idempotency_key` (unique column).
- Agent-created quotes: key = `workflow:auto:<fingerprint of configs + options + total>`, so retries reuse the quote.
- Quote revisions: `Idempotency-Key` header → `workflow:rev:<key>` (unique column).

## Events
Every agent start/finish/failure, interrupt, approval, quote revision and requirement edit is appended to
`workflow_events`. `GET /api/workflows/{id}/events` streams them as Server-Sent Events (resumable with
`Last-Event-ID`). The UI updates only from these events and API reads — there are no simulated timers.
