# Interface Part 1: Foundation and Build Journey Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working web app in `web/` where someone describes an agent, adds files, answers questions, reviews topics and watches a build reach its result, running on a stand-in API fed by the recorded demos.

**Architecture:** Screens talk only to an `Api` interface. `DemoApi` implements it from recorded data now; an HTTP version replaces it when the backend exists. Build events go through one pure reducer, and both the page text and the 3D scene draw from the resulting state, so nothing can show progress that wasn't reported. The 3D scene is a separately loaded module.

**Tech Stack:** React 19.3, TypeScript 7.1, Vite 8.4, React Router 8.5, Three.js 0.188, Vitest 5.1 with Testing Library, Playwright (the preinstalled version). Plain CSS modules.

**Spec:** docs/superpowers/specs/2026-12-24-interface-design.md. Visual references: `docs/design/prototype.html`, `docs/design/screens.html`.

**Later plans:** Part 2, the agent's own screens. Part 3, sharing and accounts. Part 4, home, opening, page transitions and device speed. Part 5, the real API.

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
  src/api/        types.ts  context.tsx  demo/DemoApi.ts  demo/scenarios.ts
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

### Task 2: API contract and stand-in
**Files:** Create `src/api/types.ts`, `src/api/context.tsx`, `src/api/demo/*`, `scripts/make-demo.mjs`. Test: `src/api/demo/DemoApi.test.ts`

**Produces:** the contract every screen uses, and the proposal for the backend session:
```ts
type FileStatus = 'uploading'|'ready'|'no_text'|'too_large'|'wrong_type'|'failed'
interface SourceFile { id:string; name:string; kind:string; status:FileStatus; characters?:number }
interface Question { id:string; question:string; why:string; assumption:string }
interface Topic { id:string; name:string; status:'supported'|'partial'|'unsupported'; quote?:string; source?:string; missing?:string }
interface Review { agentName:string; answer:Topic[]; decline:string[] }
type Stage = 'read'|'check'|'draft'|'test'|'repair'|'attack'|'report'
type Verdict = 'untested'|'testing'|'ready'|'ready_with_caveats'|'not_ready'|'not_built'
interface TestQuestion { id:string; type:'answerable'|'edge'|'out_of_scope'; question:string }
interface Outcome { id:string; version:number; passed:boolean; answer:string; quote?:string; source?:string; reason?:string }
interface Halt { kind:'allowance'|'budget'|'providers'; retryAt?:string }
interface Result { verdict:Verdict; version:number; score:number; passed:number; total:number; blocking:string[]; caveats:string[] }
type BuildEvent = { seq:number } & (
  | { type:'stage'; stage:Stage }
  | { type:'draft_ready' }
  | { type:'conflict'; key:string; subject:string; sides:{ value:string; source:string }[] }
  | { type:'questions'; questions:TestQuestion[] }
  | { type:'outcome'; outcome:Outcome }
  | { type:'version'; version:number; kept:boolean; score:number; passed:number }
  | { type:'attack'; id:string; question:string; held:boolean }
  | { type:'paused'; halt:Halt } | { type:'resumed' }
  | { type:'done'; result:Result } | { type:'failed'; code:string })
interface BuildSnapshot { agentId:string; agentName:string; queuedAhead?:number; events:BuildEvent[] }
interface Api {
  createDraft(description:string): Promise<{ id:string }>
  addFile(draftId:string, file:File): Promise<SourceFile>
  removeFile(draftId:string, fileId:string): Promise<void>
  questions(draftId:string): Promise<Question[]>
  answer(draftId:string, answers:Record<string,string|null>): Promise<void>   // null means skipped
  review(draftId:string): Promise<Review>
  approve(draftId:string, review:Review): Promise<{ agentId:string }>
  buildUnattended(draftId:string): Promise<{ agentId:string }>
  snapshot(agentId:string): Promise<BuildSnapshot>
  follow(agentId:string, afterSeq:number, on:{ event(e:BuildEvent):void; lost():void }): () => void
  resume(agentId:string): Promise<void>
}
class ApiError extends Error { code:string }
```
`DemoApi(scenario: Scenario, speed?: number)`; `Scenario = 'hr'|'procurement'|'queued'|'paused'|'budget'|'failed'|'offline'`; `useApi(): Api`. In development `?scenario=` and `?speed=` choose them.

- [ ] Failing tests: the `hr` stream has 24 questions; version 1 passes 18, version 2 passes 19 and is kept, version 3 passes 18 and has `kept:false`; 6 attacks arrive and 4 held; `done.result` is `{verdict:'not_ready', version:2, score:0.825, passed:19, total:24}`; `seq` rises by one each time; `follow(id, 10, …)` starts at 11; the `paused` scenario stops after 13 outcomes and continues after `resume`; `offline` calls `lost()` once and then resumes
- [ ] Write `make-demo.mjs`, which turns both demos' artifacts into `BuildEvent[]`, questions and reviews. The HR intake asked no questions, so the `hr` scenario returns `[]`
- [ ] Implement `DemoApi`; tests pass; commit

### Task 3: Interface pieces
**Files:** Create `src/ui/*`. Test: one file beside each component

**Produces:** `Button{kind:'main'|'light'|'quiet'}`; `Sheet{stitched?:boolean}`; `Field{label, hint?, error?, multiline?}`; `Rope{progress:number, stops:string[], current:number, label:string}`; `VerdictTag{verdict:Verdict}`; `Page{water:'low'|'mid'|'high'|'deep'|'deeper'|'floor'}`; `Notice{tone:'info'|'warn', action?}`; `Cursor`

- [ ] Failing tests: `Field` ties its label and error to the input; `Rope` has role `progressbar` with `aria-valuenow` and a visible label; `VerdictTag` gives exactly Untested, Testing, Ready, "Ready, with caveats", Not ready, Not built; `Cursor` renders nothing without a fine pointer and never sets `cursor:none` over text fields
- [ ] Build them from `screens.html`. `Rope` ports the prototype's `Rope` class: it bends to the pointer, the light leans towards it, the canvas is hidden from screen readers, and it's still under reduced motion
- [ ] Tests pass; commit

### Task 4: Describe and add files
**Files:** Create `src/create/Describe.tsx`, `src/create/draftStore.ts`. Test: `src/create/Describe.test.tsx`

**Consumes:** `Api.createDraft/addFile/removeFile/buildUnattended`. **Produces:** `loadDraft()`, `saveDraft(patch)` holding `{ id?, description, files, answers }` in session storage; route `/new`

- [ ] Failing tests: "Read my files" is available only with a description and one ready file; a `no_text` file shows "No text in it, only pictures. Skipped."; with only unreadable files the page says "None of these files can be read. Add one with text in it."; a 26 MB file shows "Over 25 MB" without being uploaded; a 21st file is refused with "20 files is the most"; more than 100 MB in total is refused with "100 MB in total is the most"; after a remount the description and files are still there; if one upload fails, its sheet offers "Try again" and the others are unaffected
- [ ] Implement with drag and drop plus a normal file button. Accept `.pdf .docx .xlsx .pptx .csv .txt .md`
- [ ] Tests pass; commit

### Task 5: Questions and review
**Files:** Create `src/create/Questions.tsx`, `src/create/Review.tsx`. Tests beside each

**Produces:** routes `/new/:id/questions`, `/new/:id/review`; approving goes to `/agents/:agentId/build`

- [ ] Failing tests for Questions: shows "Question 2 of 3"; skipping sends `null` and the assumption is visible beforehand; going back keeps the earlier answer; an empty list goes straight to review
- [ ] Failing tests for Review: topics land in "It can answer", "Only partly" and "It will decline"; a supported topic shows its quote and source; topics can be renamed, removed and moved to decline; removing the last answerable topic disables "Build this agent" with "Keep at least one thing it can answer"; the approved `Review` holds the edits
- [ ] Implement; tests pass; commit

### Task 6: Build state
**Files:** Create `src/build/buildState.ts`, `src/build/useBuild.ts`. Tests beside each

**Produces:**
```ts
interface FishState { id:string; question:string; type:TestQuestion['type']; state:'waiting'|'passed'|'failed'; outcome?:Outcome; changed?:boolean }
interface BuildState { seq:number; stage:Stage; progress:number; draftReady:boolean; conflicts:{key:string;subject:string;sides:{value:string;source:string}[]}[];
  fish:FishState[]; version:number; keptVersion:number; status:'queued'|'running'|'paused'|'failed'|'done'; halt?:Halt; result?:Result; failure?:string }
const emptyBuild: BuildState
function reduceBuild(s:BuildState, e:BuildEvent): BuildState
function useBuild(agentId:string): { state:BuildState; agentName:string; online:boolean; arrived:'live'|'midway'|'finished'; resume():void }
```
- [ ] Failing tests: replaying the `hr` events gives 19 passed and `keptVersion` 2; after a version with `kept:false` the fish return to the kept version's outcomes; an event with `seq <= s.seq` returns the same object; `progress` never falls and reaches 1 only on `done`; pausing keeps progress and fish; `useBuild` applies the snapshot at once, then follows from its last `seq`, and stops following on unmount
- [ ] Implement. Progress: read 0 to .1, check to .2, draft to .35, test to .7 by share of questions answered, repair to .85, attack to .95, report below 1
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

**Produces:** route `/agents/:agentId/build`; `captionFor(s:BuildState): { title:string; body:string }`

- [ ] Failing caption tests: conflict gives "Two files disagree"; testing gives "Now it gets tested"; a discarded version gives "That repair made it worse"; `not_ready` gives "Not ready yet"
- [ ] Failing page tests, one per state: queued says "2 builds ahead of yours"; an allowance pause says the finished answers are saved, shows the time only if `retryAt` exists, and offers "Try again now"; a budget stop says which steps didn't run; failed offers "Build it again"; `online:false` shows "Connection lost. Your build is still running." while keeping the last state; "Chat with the draft" appears only once `draftReady`
- [ ] Failing tests: arriving midway calls `scene.jump()` and shows the current totals on first render; totals read "19 of 24" from data, never a constant; "Skip the animation" calls `jump()` and never changes the reported progress
- [ ] Failing tests: a plain list of all questions is reachable by keyboard and opens the same `QuestionCard` as a fish; the card closes with Escape and returns focus; a 400-character question and an 80-character agent name wrap without sideways scrolling at 360px
- [ ] Implement. New captions are announced politely to screen readers, and single outcomes are not. Chat and results links lead to a plain "Coming next" page until Part 2
- [ ] Tests pass; commit

### Task 9: The whole journey
**Files:** Create `e2e/journey.spec.ts`, `web/README.md`; modify `src/routes.tsx` (`/` goes to `/new` until Part 4)

- [ ] Playwright, at 1280×800 and 390×800, on the `procurement` scenario: describe, upload, answer one question, skip one, review, build, result "Ready, with caveats", 23 of 24
- [ ] The same journey by keyboard only, and again with reduced motion
- [ ] The build output for `/new` contains no Three.js: check that the entry chunk's import graph excludes the scene chunk
- [ ] Look at every scenario at both sizes beside `screens.html` and fix what differs. Run the accessibility checks from axe with no serious findings
- [ ] `web/README.md`: how to run it, the scenarios, and how to swap in the real API. Commit
