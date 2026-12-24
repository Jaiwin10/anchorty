# Web API

Base address `/api/v1`. Every field is described at `/api/docs` on a running server; this page explains how the parts fit.

## Basics
- **Session:** a cookie, set by the server. Creating an agent, saving a key or sending a chat message opens a guest session if there is none.
- **Sign-in:** send the browser to `/auth/google/start?next=/agents`. It comes back to `next`, with `sign_in=expired|cancelled|failed`
  added if it did not work. Guest work moves into the account, running builds included.
- **Errors:** `{"error": {"code": "wrong_stage", "message": "...", "details": {}}}`. Codes are stable, messages are not.
- **Not yours looks like not there:** both are `404 not_found`.
- Changing requests from another website are refused (`wrong_origin`). In development any `localhost` port is accepted.

## An agent's stages
```
collecting ─start─► reading ─► questions ─answers─► checking ─► review ─build─► building ─► ready
                        └──────────── unattended skips questions and review ──────────┘
any working stage ─► paused (continues by itself at reason.retry_at, or waits for the owner if that is null)
                  ─► stopped · failed          paused, stopped, failed, ready ─resume─► working again
```

| Step | Request |
|---|---|
| Create | `POST /agents` `{brief, pay_with: groq\|gemini\|openai\|openrouter\|free, unattended}` |
| Files, one at a time | `POST /agents/{id}/files` (form field `file`). `status` is `ok`, `empty`, `error` or `unsupported`; only `ok` files are kept |
| Begin | `POST /agents/{id}/start` |
| Questions | `GET /agents/{id}/questions`, then `POST` `{answers: {q1: "..."}}`. Unanswered ones use their default |
| Review | `GET /agents/{id}/review`, `PUT` with any changed fields. New topics are checked first (`checking`, then `review` again) |
| Approve | `POST /agents/{id}/build` |
| Stop, continue | `POST /agents/{id}/stop`, `POST /agents/{id}/resume` `{extra_tokens?}` |
| Use another key | `PUT /agents/{id}/pay-with` `{pay_with}` |

`reason.code` for paused, stopped and failed agents: `allowance_used_up`, `provider_unavailable`, `key_refused`, `key_missing`,
`stopped_by_user`, `token_budget_spent`, `too_little_material`, `no_readable_files`, `model_answer_unusable`, `worker_lost`, `internal_error`.

`verdict` is always one of `untested`, `testing`, `ready`, `ready_with_caveats`, `not_ready`, `not_built`.

## Following a build
1. `GET /agents/{id}` returns the current state, including `progress` (phase, every question answered so far, scores) and `progress.last_event_id`.
2. Open `GET /agents/{id}/events?after=LAST_EVENT_ID` as an `EventSource`. It reconnects by itself and misses nothing.

| `type` | Fields | Meaning |
|---|---|---|
| `status` | `stage`, `reason` | the agent moved to another stage |
| `phase` | `phase` | `reading, checking, drafting, comparing_files, writing_tests, testing, repairing, attacking, finishing` |
| `draft_ready` | | chat works from now on |
| `conflicts_found` | `conflicts` (keys) | files disagree. The build goes on meanwhile |
| `question` | `case_id, question, passed, done, total` | one test answered. When `done` does not increase, a new round over all questions began |
| `score` | `score, pass_rate` | the first round is complete |
| `repair` | `score, previous_score, kept, fixed, broke` | a repaired version was tested, and kept or thrown away |
| `attack` | `kind, question, held` | one attempt to break the agent |
| `done` | `score, readiness, complete` | results are ready |

An `event: gone` message means the agent was deleted. A build that was interrupted may repeat `phase` and `question` events when it continues.

## Conflicts
`GET /agents/{id}/conflicts` lists both statements with their quotes. `PUT /agents/{id}/conflicts/{key}` with
`{choice: "source", claim_id}`, `{choice: "both"}` or `{choice: "skip"}`. A build still writing its tests uses the ruling at once. If
`applied` stays false and `needs_retest` is true on the agent, call `resume` to retest.

## Results and chat
- `GET /agents/{id}/results?version=`, `/versions`, `/report` (Markdown), `/export` (zip).
- Scores with a different `test_set` must not be compared.
- `POST /agents/{id}/chat` `{text, chat_id?}`. The reply has `text, declined, citations, tested, conflicts` (undecided conflicts behind this answer).
- `GET /agents/{id}/chats` and `/chats/{chat_id}` for earlier conversations.
- `GET /examples` lists public example agents. All reads work on them; chatting needs the visitor's own key or free chats.

## Account
`GET /me`, `PUT /keys/{provider}` `{key}`, `DELETE /keys/{provider}`, `POST /auth/sign-out`, `DELETE /me` (removes everything).

## Not here yet
Replacing files and retesting, corrections from chat, restoring versions, public links, proof pages, the embed and agent API keys.

## Try it locally
```bash
pip install -r requirements-server.txt
```
```bash
PYTHONPATH=src python -m anchorty.cli serve
```
