# Interface Part 3: Opening Scene and Home Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Someone who opens Anchorty for the first time gets the stitched loader, the living sea with the liquid cursor, and a home page that shows real tested answers, then starts building without leaving the world.

**Architecture:** The home page is ordinary HTML that works on its own. The 3D scene from Part 1 gains an `opening` mode and is laid behind the first screen once it has loaded; until then, or without WebGL, a picture stands in. Page changes use the browser's own view transitions. Everything below the first screen is plain HTML and CSS.

**Tech Stack:** As before. No new dependencies.

**Spec:** docs/superpowers/specs/2026-12-24-interface-design.md. Visual references: `docs/design/prototype.html` (loader, opening) and `docs/design/screens.html#home`.

**Order:** This moves ahead of sharing and accounts, which becomes Part 4.

## Global Constraints
- All earlier constraints apply: `web/` only, sentence case, no machinery words, never colour alone, contrast 4.5:1, targets 44px, everything by keyboard, "not ready" never touches the seabed, no score the recordings don't contain.
- The home page is readable and usable before any 3D code arrives, and without it.
- The first page load contains no Three.js. The scene loads after the words are on screen.
- With reduced motion: no loader, no movement, no liquid cursor, instant page changes.
- Numbers, questions and answers on the home page come from the two recorded runs, failures included. No invented testimonials, logos or user counts.
- One main action: "Build this agent" in the opening, "Build an agent" at the end.

## Review Focus
1. A slow connection or a blocked 3D file: the page is usable at once, and the loader never holds anyone up (Tasks 1 and 3).
2. Someone types in the opening before the scene arrives, or presses the button at once: nothing typed is lost and nothing jumps (Task 3).
3. Phones and touch: the reveal moves by itself, never blocks scrolling, and the carousel can be swiped (Tasks 2 and 4).
4. Going back and forth between home and the other pages: no second loader, no leaked graphics memory, scroll position kept (Tasks 1, 2 and 6).
5. The tab is hidden, or the opening is scrolled away: the scene stops using the graphics card (Task 2).

## File map
```
web/src/
  home/    Home.tsx  Opening.tsx  Loader.tsx  Carousel.tsx  Steps.tsx  Examples.tsx  tested.json
  scene/   Scene.ts  shaders.ts  SceneView.tsx  trail.ts  words.ts   (extended or new)
  ui/      transitions.css  SpeedCheck.tsx
web/scripts/make_demo.py   (also writes tested.json)
web/e2e/   home.spec.ts
```

---

### Task 1: Loader
**Files:** Create `src/home/Loader.tsx`. Test beside it

**Produces:** `Loader{ progress:number; onDone():void }`, `shouldGreet(): boolean`

- [ ] Failing tests: it shows once per tab and never with reduced motion; progress only rises and comes from real steps (fonts, scene code, first drawn frame); it ends at the latest after 4 seconds whatever has loaded; any key, click or scroll ends it at once; it's a labelled progress bar and the page behind it isn't hidden from screen readers
- [ ] The felt anchor is knitted upwards behind it with the glowing rope below, as in the prototype. Before the scene's code arrives, the anchor picture is revealed the same way with a mask
- [ ] Tests pass; commit

### Task 2: The opening mode of the scene
**Files:** Modify `src/scene/Scene.ts`, `shaders.ts`, `SceneView.tsx`; create `src/scene/trail.ts`, `src/scene/words.ts`. Tests: `src/scene/trail.test.ts`, `src/scene/words.test.ts`

**Produces:** `SceneInput` becomes `{ mode:'build'; … } | { mode:'opening'; words:HTMLElement[]; knitted:number; still:boolean }`; `class Trail { stamp(x,y,speed):void; fade(dt):void; canvas:HTMLCanvasElement }`; `linesOf(el:HTMLElement): { text:string; x:number; y:number }[]`

- [ ] Failing tests: a trail fades to nothing within 4 seconds and grows with speed up to a limit; `linesOf` returns each wrapped line once with its position
- [ ] Port the liquid reveal, the felt headline drawn from the real `h1`, the anchor's place beside it and the knitting from the prototype. The words stay real text underneath, and are shown normally until the scene has drawn them
- [ ] On touch the reveal wanders by itself. The canvas never takes touches or wheel events
- [ ] Drawing stops when the opening is out of view or the tab is hidden, and `dispose()` still frees everything
- [ ] The build page is unchanged: its browser tests pass untouched
- [ ] Commit

### Task 3: The first screen
**Files:** Create `src/home/Home.tsx`, `src/home/Opening.tsx`; modify `src/routes.tsx`. Tests beside each

- [ ] Failing tests: the heading is "Build an agent that holds." with "Describe it, add your files, and watch it get tested before anyone relies on it."; the description typed here is on the next page after "Build this agent"; an empty one goes there too; text typed before the scene arrives stays; without WebGL a picture is shown and everything works
- [ ] A visitor with a draft in progress sees "Carry on where you left off"
- [ ] Implement; tests pass; commit

### Task 4: Real answers in a cylinder
**Files:** Create `src/home/Carousel.tsx`, `src/home/tested.json`; modify `scripts/make_demo.py`. Test beside it

- [ ] Failing tests: it holds 12 recorded questions from both runs, at least 3 of them failures, each with its answer and verdict in words; Previous, Next and the arrow keys move by one; it's a native sideways scroller, so swiping works; items out of view stay readable to screen readers
- [ ] The cards turn on a cylinder as they scroll, flat with reduced motion
- [ ] Under "Every answer here was really tested", with "The ones they got wrong are here too."
- [ ] Implement; tests pass; commit

### Task 5: The way down, and two agents
**Files:** Create `src/home/Steps.tsx`, `src/home/Examples.tsx`. Tests beside each

- [ ] Failing tests: four steps along a rope: Describe it, Talk to it, Watch it get tested, Share the proof; the two recorded agents flip between who they are and their proof by click, Enter or Space, and the hidden side is hidden from screen readers and the keyboard; scores, verdicts and attack counts equal the recordings; the ready one stands on the sand and the other hangs above it
- [ ] "Chat with it" appears on an example only if `/examples` offers that agent
- [ ] The page ends on the seabed with "Build an agent" as its largest button, 1.7 times the size of the link beside it
- [ ] Implement; tests pass; commit

### Task 6: Page changes
**Files:** Create `src/ui/transitions.css`; modify `src/routes.tsx`, `src/ui/Page.module.css`, the links that move between steps. Test: `e2e/home.spec.ts`

- [ ] Going deeper (home, describe, questions, review, build), the next page rises over the last one behind a wavy waterline; going back, it sinks. Between an agent's own screens only the content changes
- [ ] Browsers without view transitions and people with reduced motion get an instant change. Focus moves to the new page's heading, and going back restores the scroll position
- [ ] Browser tests for direction, focus and scroll; commit

### Task 7: Speed, measured
**Files:** Create `src/ui/SpeedCheck.tsx`; modify `scripts/check-bundle.mjs`, `web/README.md`

- [ ] `?speed` shows frames per second, the current detail level and the graphics card's name, so it can be read on a real computer and phone
- [ ] Budgets checked at build: first page load under 170 kB of compressed script, pictures needed for the first screen under 300 kB. Add smaller pictures for phones
- [ ] The opening keeps its detail reduction, and drops the liquid reveal last
- [ ] Commit

### Task 8: The whole of it
- [ ] Browser tests at computer and phone size: loader to opening to describe with text carried over; carousel; flip; back again without a second loader; with 3D blocked; with reduced motion; by keyboard. Axe finds nothing serious
- [ ] Look at every part beside the prototype and `screens.html` and fix what differs
- [ ] All earlier browser tests and the real-server journeys still pass
- [ ] Independent review, then one round of fixes. Commit
