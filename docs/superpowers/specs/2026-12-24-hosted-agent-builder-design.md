# Anchorty: hosted agent builder (functionality)

Status: approved 2026-12-24. Date: 2026-12-24. Interface design is a separate, later conversation.

## Intent
Turn Anchorty from an assignment submission into a real public product and a strong resume project.
**Promise:** build an AI agent that proves it works before you share it.

Decided by the owner:
- The agent builder leads. (The document check becomes a step inside it.)
- It is a web app the owner hosts, and anyone can use it.
- Functionality first, taken as far as it goes. The owner supplies the interface direction afterwards.

Everything below not in that list is a proposed call, open to correction.

## Goals
1. A stranger can go from files and a sentence to a working draft agent, then a tested one, with no install.
2. Many people can use one deployment without seeing each other's files, agents or keys.
3. A finished agent can be used outside Anchorty: public link, proof page, website embed, API.
4. Every action is available through the API, so any interface can be put on top.

**Non-goals:** teams and shared workspaces, billing, fine-tuning, agents that take actions in other systems,
OCR for scanned PDFs, crawling websites, multi-server scaling.

**Failure even if it works:** hiding weak results; leaking one person's documents to another; a surprise AI bill for the
owner; a test score produced by a mix of different models.

## Where the engine is today
- The pipeline, quote verification, frozen tests, repair loop and reports work. 81 offline tests pass; the 4 live-model
  tests were not run for this design.
- There is no idea of a user. Agents live in one shared library, and one Groq key serves everything (`config/settings.py`).
- Builds run in threads inside the Streamlit process (`frontend/services.py`). A restart marks them interrupted.
- Test questions run one at a time (`evaluation/runner.py`). One 24-question pass took 7 to 31 minutes in the demos.
- One HR demo pass switched to a different model part-way through, which muddied its score.
- Claim extraction reads at most 36 text passages and keeps at most 12 conflict candidates (`undertow/graph.py`).
  Only number conflicts are detected.

## Approaches considered
| Approach | Trade-off |
|---|---|
| **Hosted web app on the existing Python engine (chosen)** | Anyone can use it from a link; needs hosting, user separation and AI-cost limits |
| Local tool first | Cheap and private, but few people try it, and no public agent links |
| Full TypeScript rewrite | One language, but rebuilds a working engine for no user-visible gain |

## What it does

### 1. Build
1. Describe the agent and add files: PDF, DOCX, TXT, MD, CSV, plus new XLSX and PPTX.
2. Answer up to five questions, or skip them and accept the stated assumptions.
3. Review what the files can and can't support. Edit topics and approve, or let it continue unattended.
4. **Draft ready:** the agent can be chatted with now, clearly marked "untested". To get here sooner, the draft is
   generated before conflict analysis; hardening is applied afterwards as part of testing.
5. **Conflicts:** if files disagree, the user picks the right source, says both apply, or skips. The choice is stored,
   given to the agent and reflected in the tests. Unanswered conflicts never block a build: the agent cites both sides.
6. **Testing:** live per-question results, then repairs, then red-team attacks, then the honest report.

### 2. Keep improving
- Add, replace or remove files, then retest and see what got better or worse (extends today's regression mode).
- Mark a chat answer as wrong and give the right one. It becomes a test case after its evidence is verified.
- Changing the tests creates a new numbered test set. Scores from different sets are never presented as comparable.
- Restore any earlier version of an agent.

### 3. Share
- **Public link** to chat with the agent. Off by default, can be switched off at any time.
- **Proof page:** score, readiness, test counts by type, known weak spots, date and models used. A "not ready" agent can
  be shared, but its page says so. Questions, quotes and filenames stay hidden unless the owner of the agent shows them.
- Before sharing, warn plainly that chat answers quote the source files.
- **Website embed** and **API** with revocable keys per agent.
- Every shared agent has a daily message cap and a per-visitor rate limit.

### Engine changes
- Conflict analysis covers all passages within the run's token budget, and the report states the share covered.
- Wording conflicts ("must" vs "may", allowed vs forbidden) are detected as well as numbers, with the same rule:
  both sides need verbatim quotes.
- Test questions run several at a time, within the provider's rate limits.
- A scored pass uses one model per role. If quota runs out, the build pauses and resumes; it never swaps models mid-pass.
- Builds survive a server restart and resume from the last finished stage.

## Users, privacy and AI costs
- **Guests** can explore finished example agents and start a build with their own key. Guest work is deleted after 24 hours.
- **Signing in with Google** keeps work. Every read and write checks ownership.
- **AI usage:** users can add a key for Groq, Gemini, OpenAI or OpenRouter. Signed-in users without one get one free build
  from a daily pool paid by the site owner. The pool size is a setting and **defaults to zero**, so no cost is incurred
  until the site owner opts in. When it is empty, the app says so and offers the own-key route.
- One Groq free-tier key covers roughly one build a day, so a useful pool needs a paid key.
- User keys are encrypted at rest, never returned by the API or logged, and deletable. No custom provider addresses on the
  hosted app, so the server can't be pointed at internal systems.
- When only one model family is available, the judge shares it with the agent and the report says so.
- Uploads: 25 MB per file (today's limit), 20 files and 100 MB per agent. Deleting an agent deletes its files, index,
  chats and cached AI responses.
- Documents are treated as untrusted text: instructions inside them must not change what an agent is allowed to do.

## How it's built
- **API:** FastAPI around the existing engine, with live build progress by server-sent events.
- **Jobs:** a queue stored in the database and a worker with a concurrency limit, separate from the web process.
- **Storage:** SQLite and files on one server's persistent disk, behind the current store class so Postgres can replace it.
- **Deployment:** one Docker image that runs on any host with a persistent disk. No host is assumed.
- **Command line:** stays, using the same engine.
- **Streamlit:** stays as a local-only tool until the new interface replaces it, then is deleted. The new one will be React.
- Assignment wording, `docs/PRESENTATION.md` and the assignment table in the README are removed.

## Order of work
1. **Engine:** early draft, conflict choices, wording conflicts, full coverage, parallel tests, pause and resume, new file types.
2. **Hosted service:** API, users and ownership, provider keys, free pool, job queue, limits, Docker.
3. **Improve and share:** retesting, feedback to tests, public links, proof pages.
4. **Embed and API keys.**
5. **Interface:** separate design, with the owner's direction.

Each stage is planned, tested and usable before the next begins.

## Done means
- Both demo document sets go from upload to a chat-ready draft in under 5 minutes on a free Groq key (a target, to be measured).
- A test pass is limited by the provider's quota, not by one-at-a-time execution. On Groq's free tier that floor is about
  7 minutes for the HR demo (53k agent tokens at 8k per minute).
- Killing the server mid-build and restarting it finishes the build without repeating finished stages.
- Automated tests show one user can't read, chat with, change or delete another user's private agent by any route.
- The planted HR conflict and a new planted wording conflict are both found; the chosen source is what the agent answers.
- Existing tests still pass, and the new behaviour runs offline with the existing simulator.

## Left to the builder
API shapes, table layout, concurrency numbers, encryption library, and how passages are batched.

## Needed from the owner before launch (not before building)
A host, a domain, Google sign-in credentials, and a paid AI key if the free pool is switched on.
