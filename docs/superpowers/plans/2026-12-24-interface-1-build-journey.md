# Interface Part 1: Foundation and Build Journey Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working web app in `web/` where someone describes an agent, adds files, answers questions, reviews topics and watches a build reach its result, connected to the real API, with a stand-in fed by the recorded demos for tests and trying things out.

**Architecture:** Screens talk only to an `Api` interface. `HttpApi` implements it against `/api/v1` (`docs/API.md`); `DemoApi` implements it from recorded data for tests and offline use. Build events go through one pure reducer, and both the page text and the 3D scene draw from the resulting state, so nothing can show progress that wasn't reported. The 3D scene is a separately loaded module.

**Tech Stack:** React 19.3, TypeScript 7.1, Vite 8.4, React Router 8.5, Three.js 0.188, Vitest 5.1 with Testing Library, Playwright (the preinstalled version). Plain CSS modules.

**Spec:** docs/superpowers/specs/2026-12-24-interface-design.md. Visual references: `docs/design/prototype.html`, `docs/design/screens.html`.

**Later plans:** Part 2, the agent's own screens. Part 3, sharing and accounts. Part 4, home, opening, page transitions and device speed. Each connects to the API as its parts land there.

## Global Constraints
- Work on `claude/frontend`, in `web/` only. Never edit `src/anchorty/`, `app.py` or `frontend/`.
- Colours: cream `#f7e9c6`, navy `#101f5c`, deep `#0a1440`, blue `#2c4fc4`, sky `#a9c6fb`, lime `#d6ff3f`, rose `#ff7d9c`. Used through CSS variables only.
- Fonts, self-hosted: Bagel Fat One (headings), Onest (reading), Doto (large numbers only).
- Sentence case. Buttons name their outcome. The words groundability, Undertow, iteration, eval and red-team never appear in the interface.
- Pass and fail are never shown by colour alone.
- Text contrast at least 4.5:1; touch targets at least 44px; every action works by keyboard.
- With reduced motion set, scenes are still and pages change instantly.
- Working screens never load Three.js.
- "Not ready" never touches the seabed.
- The interface shows no score, pass or progress that the API didn't report.

## Review Focus
1. The page is closed and reopened halfway through a build: it shows the true position at once and doesn't replay from the start (Task 8).
2. The connection drops and events are repeated or arrive twice: nothing is counted twice (Task 6).
3. The page is refreshed after typing a description: the text is still there (Task 4).
4. Every file is unreadable: the build can't start, and the page says why and what to add (Task 4).
5. A test set of 20 or 80 questions rather than 24, or a very long agent name or question: totals, fish and layout still work (Tasks 7 and 8).

## File map
```
web/
  index.html  package.json  vite.config.ts  tsconfig.json  playwright.config.ts
  public/art/            scene pictures (moved from docs/design/art)
  scripts/make-demo.mjs  demos/*/artifacts -> src/api/demo/*.json
  src/main.tsx  src/routes.tsx
  src/look/       tokens.css  base.css  felt.ts
  src/ui/         Button  Sheet  Field  Rope  Verdict  Page  Notice  Cursor
  src/api/        types.ts  context.tsx  http/HttpApi.ts  demo/DemoApi.ts  demo/scenarios.ts
  src/create/     Describe  Questions  Review  draftStore.ts
  src/build/      buildState.ts  useBuild.ts  captions.ts  BuildPage  QuestionCard
  src/scene/      Scene.ts  shaders.ts  felt3d.ts  SceneView.tsx  layout.ts
  e2e/            journey.spec.ts  states.spec.ts
```

---

### Task 1: App shell, look and texture
**Files:** Create `web/` config files, `src/main.tsx`, `src/routes.tsx`, `src/look/*`; move `docs/design/art/*` to `web/public/art/` and point `docs/design/screens.html` at it; add `node_modules` and `web/dist` to `.gitignore`. Test: `src/look/look.test.ts`

**Produces:** `makeFeltTile(size?: number, seed?: number): HTMLCanvasElement`, `installFelt(): void` (sets `--felt`); CSS variables `--cream --navy --deep --blue --sky --lime --rose --felt`; scripts `dev`, `build`, `test`, `e2e`, `typecheck`

- [ ] Scaffold with exact versions pinned. Fonts come from `@fontsource/bagel-fat-one`, `@fontsource-variable/onest` and `@fontsource/doto`; if Doto 900 isn't in its package, vendor the file with its licence
- [ ] Failing test: each token in `tokens.css` equals the value in Global Constraints; `contrast(navy, cream)`, `contrast(cream, blue)`, `contrast(navy, lime)` and `contrast(cream, deep)` are each `>= 4.5`
- [ ] Port the fibre generator from `feltTile()` in the prototype into `felt.ts`; write `tokens.css` and `base.css` (selection, focus ring, reduced motion, scrollbars)
- [ ] `npm test && npm run typecheck && npm run build` pass; commit

### Task 2: API types, real client and stand-in
**Files:** Create `src/api/types.ts`, `src/api/context.tsx`, `src/api/http/HttpApi.ts`, `src/api/demo/*`, `scripts/make-demo.mjs`. Test: beside each client

**Consumes:** `docs/API.md`; exact shapes in `src/anchorty/server/views.py` and `files.py`. Field names stay as the API sends them.

**Produces:**
```ts
type Stage = 'collecting'|'reading'|'questions'|'checking'|'review'|'building'|'ready'|'paused'|'stopped'|'failed'
type Phase = 'reading'|'checking'|'drafting'|'comparing_files'|'writing_tests'|'testing'|'repairing'|'attacking'|'finishing'
type Verdict = 'untested'|'testing'|'ready'|'ready_with_caveats'|'not_ready'|'not_built'
type Provider = 'groq'|'gemini'|'openai'|'openrouter'
interface Reason { code:string; retry_at?:string|null }
interface SourceFile { name:string; size:number; status:'ok'|'empty'|'error'|'unsupported'; characters:number; kept:boolean }
interface Question { id:string; question:string; why:string; default:string }
interface Topic { topic:string; status:'can_answer'|'partly'|'cannot_answer'|'unchecked'; missing:string; quotes:{source:string;quote:string}[] }
interface Review { name:string; purpose:string; audience:string; tone:string; answers:Topic[]; declines:string[]; assumptions:string[] }
interface Asked { case_id:string; question:string; passed:boolean }
interface Progress { phase:Phase|null; draft_ready:boolean; questions:{done:number;total:number;results:Asked[]}|null; scores:number[]; last_event_id:number }
interface Agent { id:string; name:string|null; brief:string; stage:Stage; reason:Reason|null; verdict:Verdict; score:number|null; progress:Progress }
type BuildEvent = { id:number } & (
  | { type:'status'; stage:Stage; reason:Reason|null } | { type:'phase'; phase:Phase } | { type:'draft_ready' }
  | { type:'conflicts_found'; conflicts:string[] }
  | ({ type:'question'; done:number; total:number } & Asked) | { type:'score'; score:number; pass_rate:number }
  | { type:'repair'; score:number; previous_score:number; kept:boolean; fixed:unknown; broke:unknown }
  | { type:'attack'; kind:string; question:string; held:boolean } | { type:'done'; score:number; readiness:Verdict; complete:boolean })
interface Api {
  me(): Promise<Me>                              // shape from GET /me
  saveKey(provider:Provider, key:string): Promise<void>
  create(brief:string, pay_with:Provider|'free', unattended:boolean): Promise<Agent>
  agent(id:string): Promise<Agent>
  addFile(id:string, file:File): Promise<SourceFile>
  files(id:string): Promise<SourceFile[]>
  removeFile(id:string, name:string): Promise<void>
  start(id:string): Promise<void>
  questions(id:string): Promise<Question[]>
  answer(id:string, answers:Record<string,string>): Promise<void>   // skipped questions are left out
  review(id:string): Promise<Review>
  saveReview(id:string, change:Partial<Omit<Review,'answers'>> & { answers?:string[] }): Promise<void>
  build(id:string): Promise<void>
  resume(id:string): Promise<void>
  results(id:string): Promise<Results>           // shape from views.results
  conflicts(id:string): Promise<Conflict[]>      // shape from GET /conflicts
  follow(id:string, after:number, on:{ event(e:BuildEvent):void; online(yes:boolean):void; gone():void }): () => void
}
class ApiError extends Error { code:string; details:Record<string,unknown> }
```
`DemoApi(scenario: Scenario, speed?: number)`; `Scenario = 'hr'|'procurement'|'paused'|'budget'|'failed'|'offline'`; `useApi(): Api`. The app uses `HttpApi` unless `?scenario=` is given in development.

- [ ] Check the assumed request body of `PUT /review` and the shapes of `Me`, `Results` and `Conflict` against `app.py`, and correct the types above where they differ
- [ ] Failing `HttpApi` tests with a fake `fetch`: an error body becomes `ApiError` with its `code`; a network failure becomes code `offline`; file names are URL-encoded; `follow` opens `events?after=N`, reports `online(false)` on error and `online(true)` on reopening, and calls `gone()` for the `gone` message
- [ ] Failing `DemoApi` tests: the `hr` run has 24 questions, passing 18, 19, then 18; the first repair is kept and the second isn't; it ends `not_ready` at 0.825; 6 attacks arrive and 4 held; ids always rise; `follow(id, n)` sends only ids above `n`; `paused` stops after 13 questions and continues after `resume`; `offline` drops and returns
- [ ] Write `make-demo.mjs` from the demos' artifacts. The HR intake asked no questions, so `hr` skips that stage
- [ ] Implement both; add a Vite proxy for `/api` to port 8000; tests pass; commit

### Task 3: Interface pieces
**Files:** Create `src/ui/*`. Test: one file beside each component

**Produces:** `Button{kind:'main'|'light'|'quiet'}`; `Sheet{stitched?:boolean}`; `Field{label, hint?, error?, multiline?}`; `Rope{progress:number, stops:string[], current:number, label:string}`; `VerdictTag{verdict:Verdict}`; `Page{water:'low'|'mid'|'high'|'deep'|'deeper'|'floor'}`; `Notice{tone:'info'|'warn', action?}`; `Cursor`

- [ ] Failing tests: `Field` ties its label and error to the input; `Rope` has role `progressbar` with `aria-valuenow` and a visible label; `VerdictTag` gives exactly Untested, Testing, Ready, "Ready, with caveats", Not ready, Not built; `Cursor` renders nothing without a fine pointer and never sets `cursor:none` over text fields
- [ ] Build them from `screens.html`. `Rope` ports the prototype's `Rope` class: it bends to the pointer, the light leans towards it, the canvas is hidden from screen readers, and it's still under reduced motion
- [ ] Tests pass; commit

### Task 4: Describe and add files
**Files:** Create `src/create/Describe.tsx`, `src/create/draftStore.ts`. Test: `src/create/Describe.test.tsx`

**Consumes:** `Api.me/saveKey/create/addFile/removeFile/start`. **Produces:** `loadDraft()`, `saveDraft(patch)` holding `{ id?, description, answers }` in session storage (never a key); route `/new`. The agent is created when the first file is added or the page is submitted

- [ ] Failing tests: "Read my files" is available only with a description and one ready file; an `empty` file shows "No text in it, only pictures. Skipped."; with only unreadable files the page says "None of these files can be read. Add one with text in it."; a 26 MB file shows "Over 25 MB" without being uploaded; a 21st file is refused with "20 files is the most"; more than 100 MB in total is refused with "100 MB in total is the most"; after a remount the description and files are still there; with no saved key, the page asks for one before starting and clears the field after saving; the free build is offered only when `me()` says it's available; if one upload fails, its sheet offers "Try again" and the others are unaffected
- [ ] Implement with drag and drop plus a normal file button. File sizes, counts and types come from `me().limits`, never from constants; the numbers in the tests above are its defaults. A description needs 10 to 4000 characters
- [ ] Tests pass; commit

### Task 5: Questions and review
**Files:** Create `src/create/Questions.tsx`, `src/create/Review.tsx`. Tests beside each

**Produces:** routes `/new/:id/questions`, `/new/:id/review`; approving goes to `/agents/:id/build`

- [ ] Failing tests for Questions: shows "Question 2 of 3"; a skipped question is left out of the answers and its `default` is visible beforehand; going back keeps the earlier answer; while `stage` is `reading` or `checking` a plain waiting screen shows; the page follows the agent's stage, so opening the wrong address goes to the right one
- [ ] Failing tests for Review: topics land in "It can answer", "Only partly" and "It will decline"; a `can_answer` topic shows its quote and source; after adding a topic the page waits for `checking` to finish and shows its new status; topics can be renamed, removed and moved to decline; removing the last answerable topic disables "Build this agent" with "Keep at least one thing it can answer"; edits are saved before `build` is called
- [ ] Implement; tests pass; commit

### Task 6: Build state
**Files:** Create `src/build/buildState.ts`, `src/build/useBuild.ts`. Tests beside each

**Produces:**
```ts
interface FishState { key:string; question?:string; state:'waiting'|'passed'|'failed' }   // key is the case_id once asked
interface BuildState { lastId:number; stage:Stage; reason:Reason|null; phase:Phase|null; progress:number; draftReady:boolean; conflicts:string[];
  round:number; asked:Asked[]; total:number; kept:Asked[]; keptScore:number|null; lastRepair?:{kept:boolean;score:number}; attacks:{question:string;held:boolean}[];
  verdict:Verdict; score:number|null }
function fromAgent(a:Agent): BuildState
function reduceBuild(s:BuildState, e:BuildEvent): BuildState
function fish(s:BuildState): FishState[]        // always `total` long
function useBuild(id:string): { state:BuildState; name:string|null; online:boolean; gone:boolean; arrived:'live'|'midway'|'finished'; results?:Results; resume():void }
```
- [ ] Failing tests: the `hr` events end with 19 of 24 in `kept`; a `question` whose `done` doesn't increase starts a new round; a repair that isn't kept restores the earlier round's fish; an event with `id <= s.lastId` returns the same object; repeated `phase` and `question` events after an interruption change no totals; `progress` never falls and reaches 1 only on `done`; pausing keeps progress and fish; `useBuild` starts from `GET /agents/{id}`, follows from `last_event_id`, fetches results after `done`, and stops following on unmount
- [ ] Implement. Progress: reading to .1, checking to .2, drafting to .35, comparing and writing tests to .45, testing to .7 by share answered, repairing to .85, attacking to .95, finishing below 1
- [ ] Tests pass; commit

### Task 7: The 3D scene
**Files:** Create `src/scene/*`. Tests: `src/scene/layout.test.ts`, `e2e/states.spec.ts`

**Consumes:** `BuildState`. **Produces:**
```ts
interface SceneInput { mode:'loading'|'opening'|'build'; build?:BuildState; files:string[]; still:boolean; picked?:string }
class Scene { constructor(canvas:HTMLCanvasElement); set(i:SceneInput):void; jump():void; fishAt(x:number,y:number):string|undefined; dispose():void }
function depthFor(b:BuildState): number        // 0 surface to 1 seabed
function fishSize(count:number, width:number): number
```
- [ ] Failing tests: `depthFor` is 1 only for `ready` and `ready_with_caveats`, at most .9 for every other state, and never falls while a build runs; `fishSize` shrinks from 24 to 80 fish and stays at least 0.4
- [ ] Port the shaders, felt solids, genie, dots and swarm from `prototype.html`, split into the files above. Replace its fixed timeline with movement towards the state it's given. Set `outputColorSpace` to linear, because the prototype ran on Three 0.149
- [ ] Keep the automatic detail reduction. Stop drawing when the tab is hidden. `dispose()` frees every geometry, material and texture
- [ ] `SceneView` loads `Scene` with a dynamic import, and shows the matching picture from `art/` if WebGL is missing or lost
- [ ] Screenshots at 1280×800 and 390×800 for: start, 20 fish, 80 fish, ready, not ready. Look at each beside the prototype; commit

### Task 8: Live build page
**Files:** Create `src/build/BuildPage.tsx`, `captions.ts`, `QuestionCard.tsx`. Tests beside each

**Produces:** route `/agents/:id/build`; `captionFor(s:BuildState): { title:string; body:string }`

- [ ] Failing caption tests: conflict gives "Two files disagree"; testing gives "Now it gets tested"; a discarded version gives "That repair made it worse"; `not_ready` gives "Not ready yet"
- [ ] Failing page tests, one per state: building with no phase yet says it's waiting to start; `allowance_used_up` says the finished answers are saved, shows the time only if `retry_at` exists, and offers "Try again now"; `token_budget_spent`, `key_refused`, `key_missing`, `too_little_material`, `no_readable_files`, `stopped_by_user` and an unknown code each give a sentence and one next step; `online:false` shows "Connection lost. Your build is still running." while keeping the last state; "Chat with the draft" appears only once `draftReady`
- [ ] Failing tests: arriving midway calls `scene.jump()` and shows the current totals on first render; totals read "19 of 24" from data, never a constant; "Skip the animation" calls `jump()` and never changes the reported progress
- [ ] Failing tests: while the build runs a card shows the question and whether it passed, and the answer, quote and reason once results exist; a plain list of all questions is reachable by keyboard and opens the same `QuestionCard` as a fish; the card closes with Escape and returns focus; a 400-character question and an 80-character agent name wrap without sideways scrolling at 360px
- [ ] Implement. New captions are announced politely to screen readers, and single outcomes are not. Chat and results links lead to a plain "Coming next" page until Part 2
- [ ] Tests pass; commit

### Task 9: The whole journey
**Files:** Create `e2e/journey.spec.ts`, `e2e/server.spec.ts`, `web/README.md`; modify `src/routes.tsx` (`/` goes to `/new` until Part 4)

- [ ] Playwright, at 1280×800 and 390×800, on the `procurement` scenario: describe, upload, answer one question, skip one, review, build, result "Ready, with caveats", 23 of 24
- [ ] The same journey by keyboard only, and again with reduced motion
- [ ] One run against the real server with its offline simulator (`tests/simulator.py`, started the way `tests/server/` does): describe, upload the HR files, build, reach a result, then reload halfway through a second build
- [ ] The build output for `/new` contains no Three.js: check that the entry chunk's import graph excludes the scene chunk
- [ ] Look at every scenario at both sizes beside `screens.html` and fix what differs. Run the accessibility checks from axe with no serious findings
- [ ] `web/README.md`: how to run it with the real server, and the scenarios. Commit
