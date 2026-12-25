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
| Edit before starting | `PUT /agents/{id}` `{brief?, unattended?}`, only while `collecting` |
| Files, one at a time | `POST /agents/{id}/files` (form field `file`). `status` is `ok`, `empty`, `error` or `unsupported`; only `ok` files are kept. `507 storage_full` means that the site's disk is nearly full |
| A web page as a file | `POST /agents/{id}/pages` `{url, replaces?}`. Same answer as an upload, with `url`. Refusals: `bad_address`, `page_gone`, `page_refused`, `page_unreachable`, `wrong_type`, `too_large` |
| Begin | `POST /agents/{id}/start` |
| Questions | `GET /agents/{id}/questions`, then `POST` `{answers: {q1: "..."}}`. Unanswered ones use their default |
| Review | `GET /agents/{id}/review`, `PUT` with any changed fields. New topics are checked first (`checking`, then `review` again) |
| Approve | `POST /agents/{id}/build` |
| Stop, continue | `POST /agents/{id}/stop`, `POST /agents/{id}/resume` `{extra_tokens?}` |
| Use another key | `PUT /agents/{id}/pay-with` `{pay_with}` |

`reason.code` for paused, stopped and failed agents: `allowance_used_up`, `provider_unavailable`, `key_refused`, `key_missing`,
`stopped_by_user`, `token_budget_spent`, `too_little_material`, `no_readable_files`, `model_answer_unusable`, `worker_lost`, `internal_error`.

`verdict` and `score` describe a finished version. Until there is one, `score` is null, also when a build was interrupted after its first
round. `verdict` is always one of `untested`, `testing`, `ready`, `ready_with_caveats`, `not_ready`, `not_built`.

## Following a build
1. `GET /agents/{id}` returns the current state, including `progress` (phase, every question answered so far, scores; after a repair
   that was thrown away, the answers of the version that was kept; starts afresh with a retest) and `progress.last_event_id`.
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
| `scan` | `file, done, total` | a scanned page or photo was read, before anything else starts |
| `pages_changed` | `changed, gone, unreadable` (file names) | a watched web page has new text, has vanished since the last look, or could not be read for the fourth day in a row. Each is said once |
| `trial` | `trial_id, model, status, done, total` | progress of a model trial. The agent itself stays `ready` |

An `event: gone` message means the agent was deleted. A build that was interrupted may repeat `phase` and `question` events when it continues.

## Conflicts
`GET /agents/{id}/conflicts` lists both statements with their quotes. `PUT /agents/{id}/conflicts/{key}` with
`{choice: "source", claim_id}`, `{choice: "both"}` or `{choice: "skip"}`. A build still writing its tests uses the ruling at once. If
`applied` stays false and `needs_retest` is true on the agent, call `resume` to retest.

## Changing a finished agent
Everybody keeps talking to the current version until a retest is done.

1. Change files with the same file routes (`?replaces=NAME` swaps one), rule on conflicts, or correct an answer.
2. The agent now has `needs_retest: true`. Call `resume`. Without changes that answers `409 nothing_changed`.
3. When it is `ready` again, `version` has gone up. `GET /agents/{id}/versions/{n}/changes?since=` lists `better`, `worse`, `unchanged`,
   `out_of_date` (old tests whose evidence is gone) and `new`.

- **Corrections:** `POST /agents/{id}/corrections` `{question, kind: "answer", right_answer}` or `{question, kind: "decline"}`. The right
  answer must be in the files, otherwise `422 not_in_files`. `GET` shows `waiting_for_retest`, `tested` or `out_of_date`; `DELETE` removes one.
- **Versions:** `GET /agents/{id}/versions`. Only versions with the same `test_set` number can be compared by score.
- **Going back:** `POST /agents/{id}/versions/{n}/restore` brings back that version with its files. Restoring the current version discards
  untested file changes, also after a retest failed. Rulings and corrections are kept.
- Agents paid by the free pool cannot be retested until they are moved to an own key.

## Web pages, scans and photos
- `PUT /agents/{id}/watch` `{mode: off|notify|retest}` looks at the agent's web pages once a day. `notify` sets `needs_retest`; `retest` also
  runs it, on the owner's own key. If such a retest gives a worse verdict, the new version is kept but not published: the agent stays
  `ready` with `reason.code` `new_version_held_back` and `reason.version`; `restore` that version to publish it anyway.
- `GET /agents/{id}/files` says `gone: true` for a page that is no longer there, and `unread_since` (a time) while a page cannot be read.
  The last text is kept in both cases.
- `POST /agents/{id}/pages/check` looks now. It returns the file names that `changed`, are `gone`, or `failed` to be checked or saved.
- `failed_pages` in the file list counts scanned pages that could not be read. Each build tries them again.
- Scanned pages, `png`, `jpg` and `webp` files are accepted with `scanned_pages` above 0 and `characters` 0. They are read when the agent
  starts or is retested, up to 60 pages. Their `warnings` say that numbers should be checked.
- Citations carry the `url` of a web page, in answers and in test results.

## Trying other AI models
- `GET /keys/{provider}/models` lists what a saved key can use.
- `POST /agents/{id}/trials` `{model}` asks the current version's own test questions with that model. `GET` returns `current` and `trials`, each with
  `score`, `pass_rate`, `by_type`, `tokens_per_answer` and `seconds_per_answer` (the model's own time; null if unknown); trials also list what got `better` and `worse`. `POST /stop` stops one.
- `PUT /agents/{id}/model` `{model}` switches. People keep the tested model until a retest is done. An empty `model` goes back to the usual one.
- `resume` answers `409 busy` while a trial runs. A trial that still waits gives way to the retest and becomes `stopped`.

## Learning from visitors
- `GET /agents/{id}/insights?days=` counts questions and lists `gaps`: questions the agent declined or that got a thumbs down, grouped by
  meaning, most frequent first. Close one by adding a file or a correction. Owners see single questions, never conversations; the proof
  page says so with `questions_seen_by_owner`, and the interface has to show that to visitors.
- `POST /public/{slug}/feedback` `{chat_id, message_id, helpful}`.
- With `contact: true` in the share settings visitors can `POST /public/{slug}/contact` `{contact, note?, chat_id?}`. It lands in
  `GET /agents/{id}/inbox`, with the conversation up to that moment if `chat_id` was given. Deleted after 90 days, or with `DELETE /agents/{id}/inbox/{id}`.
- `suggested` in the share settings are up to four questions to offer visitors; `GET /agents/{id}/suggestions` proposes some that pass.

## Sharing
Needs a tested agent, a signed-in owner and the owner's own key.

- `PUT /agents/{id}/share` `{enabled, understood_quotes, show_details, daily_messages, embed, embed_sites}`. Switching on without
  `understood_quotes` answers `409 confirm_quotes`: show the warning, then send it again. The address survives switching off and on.
- `GET /public/{slug}` is the proof page: verdict, score, results by type, attacks, weak spots, date and models. Show it when
  `independent_judge` is false: the agent was judged by a model of its own family, which can be lenient. `details` stays null unless
  the owner shows questions and file names. A link that is off answers `410 link_off`.
- `POST /public/{slug}/chat` `{text, chat_id?}`. Limits: `too_fast` for one visitor, `daily_limit` for everybody together. Any problem with
  the owner's key is only `503 unavailable`. Conversations are deleted after 30 days.
- **Embed:** `embed_code` in the share settings is ready to paste. The page is `/a/{slug}?embed=1`. Only `/a/` pages of agents that switched
  embedding on can be framed, and only by `embed_sites` if any are given.
- **Other programs:** `POST /agents/{id}/api-keys` `{name, daily_messages}` returns `key` once. Then, from a server:
  ```bash
  curl https://YOUR-DOMAIN/api/v1/ask -H "Authorization: Bearer ak_..." -H "Content-Type: application/json" -d '{"text": "How many days of leave do I get?"}'
  ```

- **Claude and other AI apps** can use an agent as a tool through MCP (streamable HTTP): address `https://YOUR-DOMAIN/api/v1/mcp`, header
  `Authorization: Bearer ak_...`. It offers one tool, `ask`.

## Results and chat
- `GET /agents/{id}/results?version=`, `/report` (Markdown), `/export` (zip).
- `client_id` (a UUID made by the sender) can go with every chat message, also public ones and `/ask`. Sending the same message with it again within a day returns
  the stored answer without asking or counting twice; while it is being answered that is `409 still_answering`.
- `POST /agents/{id}/chat` `{text, chat_id?, client_id?}`. The reply has `text, declined, citations, tested, conflicts` (undecided conflicts behind this answer).
- `GET /agents/{id}/chats` and `/chats/{chat_id}` for earlier conversations.
- `GET /examples` lists public example agents. All reads work on them; chatting needs the visitor's own key or free chats.

## Account
`GET /me` (also says who runs the site: `operator {name, contact}`), `PUT /keys/{provider}` `{key}`, `DELETE /keys/{provider}`, `POST /auth/sign-out`, `DELETE /me` (removes everything).

## Try it locally
```bash
pip install -r requirements-server.txt
```
```bash
PYTHONPATH=src python -m anchorty.cli serve
```
