# Anchorty: interface design

Status: approved 2026-12-24. Date: 2026-12-24. Builds on [the approved functionality design](2026-12-24-hosted-agent-builder-design.md).

- Prototype of the opening and the live build: https://claude.ai/artifact/Q5aFBreAAE4gWvLP7NasEw (private to the owner)
- Every other screen: https://claude.ai/artifact/XKgv7JU8nXqZjqSmt2Y9RG (private to the owner)

## Intent
Replace the Streamlit dashboard with something people remember, and make "tested before you share it" visible.

**What the owner asked for:** futuristic, smooth, flowing and Gen Z; cream and dark blue; several strong fonts; felt, halftone and
landscapes; its own cursor and loading page; a glowing, interactive loading bar while an agent is made; carousels welcome;
at least six of the ten supplied website effects; nothing that looks AI-made. The owner approved the prototype's look.

**Failure even if it works:** it looks like a template; effects get in the way of reading; a weak result looks like a success;
it stutters on an ordinary laptop.

**Non-goals:** a dark/light switch, sound, native apps, theming by users, showing internal pipeline terms.

## The idea
One handmade felt sea. Cream above the water, deep blue below. Building an agent lowers an anchor.
**Depth means progress, and the seabed means ready.** An agent that is "not ready" always hangs visibly above it.
(The prototype lands a not-ready agent on the seabed. The real build must stop short instead.)

| Element | Meaning, everywhere |
|---|---|
| Octopus | An agent. Each gets one of a few felt colours |
| Fish | One test question. Blue is waiting, lime swims, pink floats belly-up. Never colour alone |
| Rope | Progress, and the navigation inside an agent |
| Lime | Light: progress, passes, the current place, the main action underwater |
| Felt sheet | A file, or anything to be read |

## Approaches
| Approach | Trade-off |
|---|---|
| **One world, two volumes (chosen by the owner)** | Full spectacle for the opening, build and proof; the same look, but calm, for chat, reports and settings |
| Wild landing page, ordinary app | Quicker, but the character ends at sign-in |
| Everything in 3D | Most dramatic; heavy on phones and tiring daily |

## Look
- **Colour:** cream `#f7e9c6`, navy `#101f5c`, deep `#0a1440`, blue `#2c4fc4`, sky `#a9c6fb`, lime `#d6ff3f`, rose `#ff7d9c`.
- **Type:** Bagel Fat One for headings, Onest for reading, Doto for large numbers only. Self-hosted.
- **Material:** one generated fibre texture on every surface; stitched dashes only on the sheet that matters most on a screen.
- **Copy:** plain words, sentence case. Buttons say what happens. No "groundability", "Undertow" or "iteration" in the interface.

## Effects, seven of the ten
| Effect | Where |
|---|---|
| Liquid cursor reveal | Opening scene |
| Genie scroll | Files pulled into the anchor |
| Particle disintegration | Files become dots, dots become the agent |
| Agentic build | Test questions swarm as fish |
| Cylinder carousel | Real tested questions on the home page |
| 3D product flip | Example agents flip from chat to proof |
| Clip-path reveal | A rising waterline between pages |

## Screens
| Screen | Address | What it must do |
|---|---|---|
| Home | `/` | Opening scene, tested-question carousel, four steps, two example agents, one main action |
| Describe | `/new` | Description, files, which key will pay, or build unattended |
| Questions | `/new/:id/questions` | One at a time, five at most; skipping shows the assumption it will use |
| Review | `/new/:id/review` | Can answer (with quotes), only partly (with what's missing), will decline; all editable |
| Live build | `/agents/:id/build` | The prototype's sequence, driven by real events |
| Chat | `/agents/:id/chat` | Quotes, declines, "This is wrong", conflict and untested notices |
| Conflict | `/agents/:id/conflicts/:key` | Pick a side, both apply, or skip. Says what the agent will now answer |
| Results | `/agents/:id/results` | Opens with what still fails; every question readable; attacks; full report download |
| Files | `/agents/:id/files` | Add, replace, remove, retest; what got better, worse or out of date |
| Versions | `/agents/:id/versions` | Depth by score, restore any version |
| Share | `/agents/:id/share` | Link, embed, API keys. The quoting warning comes before the link exists |
| Your agents | `/agents` | All agents hanging by progress. More than eight becomes a searchable list |
| Account | `/account` | AI keys, free build, sign out, delete account |
| Sign in | dialog | Offered when there is something to keep; guests can carry on |
| Proof page | `/p/:slug` | Public. Verdict, score, types, weak spots, date, models |
| Public chat | `/a/:slug` | Public. Verdict always visible. The website embed is this page, smaller |

Inside an agent, Chat, Results, Files, Versions and Share are knots on a rope: down the left on a computer, across the top on a phone.

## States every screen must handle
- **Nothing yet, loading, failed:** say what happened in plain words and give one next step. Typed text and files are never lost.
- **Files:** uploading, read, no readable text, too large, wrong type. One bad file never blocks the others.
- **Build:** waiting in line, running, paused (allowance used up, with a time if known), stopped (budget spent), failed, done.
  Closing the page never stops a build; returning shows the true position, without replaying the animation.
- **Live connection lost:** say so, keep the last known state, reconnect by itself.
- **Verdict:** untested, testing, ready, ready with caveats, not ready, not built. Same wording and colour everywhere.
- **Different test sets:** scores never share a depth chart; the interface says they can't be compared.
- **Keys:** none, working, refused, allowance used up. Free build: off (hidden entirely), available, all taken.
- **Public link:** on, switched off, daily limit reached, visitor sending too fast.
- **Guest:** always shown when the work will be deleted.

## Motion and comfort
- The build sequence follows real events. It may slow down or linger, but never shows progress that hasn't happened.
- A "skip the animation" control is always available during a build, and returning visitors get a short loader.
- With reduced motion set, scenes are still and pages change instantly. Nothing depends on the cursor.
- Touch devices get the normal pointer and a self-moving reveal. The custom cursor is for a mouse only.
- All text and controls are real page elements, so keyboards and screen readers work. Fish have a plain list equivalent.
- Text contrast at least 4.5:1; touch targets at least 44px.

## Speed targets
- Working screens show readable content within 2 seconds on a mid-range phone on 4G, and never load the 3D code.
- The opening is usable before the 3D arrives; without WebGL it falls back to a still picture.
- 50 frames a second or better on an integrated-graphics laptop, lowering detail automatically. To be measured on real hardware.

## How it's built (proposed)
- React, TypeScript and Vite in `web/`, on the branch `claude/frontend`. `src/anchorty/` belongs to the other session.
- Three.js for one shared scene used by the opening, live build and proof page. Working screens use pictures rendered from it.
- Plain CSS with shared colour, type and texture values. No component kit: the look is the product. The libraries in the supplied
  design skills were considered and none is needed.
- Until the API exists, the app runs on a stand-in fed by the two recorded demos. The same stand-in drives the tests.

## What the interface needs from the API
1. Create a draft agent from a description, upload files one by one with a readable or not-readable result for each.
2. Questions with why they matter and the default; topics with status, quote, source and what's missing; edit and approve.
3. A build event stream that can resume from the last event seen: stage changes, draft ready, conflict found, each question's
   verdict, repair kept or thrown away, attack result, paused with reason and retry time, done.
4. A snapshot of a build's current state, for opening the page mid-build.
5. Conflicts with a stable key, both quotes and sources, and rulings of `source`, `both` or `skip` (matches `undertow/rulings.py`).
6. Results per version: verdict, blocking reasons, caveats, per-type counts, every question with answer, quote and reason, attacks.
7. Chat with citations and declines, corrections, retest comparison, versions with their test-set number, restore.
8. Share settings, public slug pages, embed, agent keys, provider keys (last four characters and status only), free-build status.
9. Errors carry a stable code, so the interface writes the sentence.

## Order of work
1. Foundation: `web/`, look, texture, buttons, sheets, rope, cursor, stand-in API.
2. Build journey: describe, questions, review, live build, paused and failed states.
3. The agent: chat, conflicts, results, files, versions.
4. Sharing and accounts: share, proof page, public chat, embed, your agents, account, sign-in.
5. Home and opening scene, page transitions, speed work on real devices.
6. Connect to the real API as each part lands, then remove Streamlit.

## Done means
- A new person gets from the home page to chatting with a draft without help, on a computer and on a phone.
- Every state above can be shown on demand from the stand-in API, and has been looked at in both sizes.
- The whole journey works by keyboard alone and with reduced motion.
- Nothing in `web/` shows a score, a pass or progress that the API didn't report.

## Left to the builder
Component boundaries, file layout, exact timings, how scene pictures are produced, and test tooling.

## Open, for the owner
"Single U landscapes" was a dictation slip. This design reads it as wide, painterly, layered landscapes, as in the prototype.
