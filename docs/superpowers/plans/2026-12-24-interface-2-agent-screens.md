# Interface Part 2: Agent Screens Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything an owner does with an agent after it exists: chat with it, settle conflicts, correct wrong answers, read its full results, change its files, retest, and go back to an earlier version.

**Architecture:** An `AgentFrame` holds the rope navigation, the agent's name and verdict, and one notice about untested changes. Each screen is a child route that reads the agent from the frame. No screen loads the 3D code; they use the pictures from Part 1. The live build page stays the one place that shows a build or retest running.

**Tech Stack:** As in Part 1. No new dependencies.

**Spec:** docs/superpowers/specs/2026-12-24-interface-design.md. Server contract: docs/API.md ("Changing a finished agent", "Conflicts", "Results and chat"). Visual reference: `docs/design/screens.html` (chat, conflict, results, files, versions).

**Later plans:** Part 3, sharing, proof page, your agents, account and sign-in. Part 4, home and opening scene.

## Global Constraints
- All of Part 1's constraints apply: `web/` only, sentence case, no machinery words, never colour alone, contrast 4.5:1, targets 44px, everything by keyboard, still with reduced motion, no score or progress the server didn't report.
- Working screens never load Three.js.
- Scores with a different `test_set` never share a chart, and the page says they can't be compared.
- While a change is being tested, people keep talking to the previous version, and the page says so.
- "Not ready" never touches the seabed.
- A destructive action never sits beside the main one and always asks once more.
- Text the server returns is shown as text, never as HTML.

## Review Focus
1. A message fails to send: the words are still there, can be sent again, and never appear twice (Task 3).
2. The key runs out or is refused in the middle of a chat: the conversation stays and the key can be replaced right there (Task 3).
3. A retest is running or paused: chat, results and versions still open, showing the version in use, instead of jumping to the build page (Task 2).
4. A conflict has three statements, or the same file on both sides: every statement can be picked, and they can be told apart (Task 4).
5. An agent with 30 versions across several test sets, or 20 files with very long names, on a phone (Tasks 7 and 8).

## File map
```
web/src/
  agent/   AgentFrame.tsx  useAgentScreen.ts  Chat.tsx  Message.tsx  Correct.tsx
           Conflicts.tsx  ResultsPage.tsx  School.tsx  FilesPage.tsx  Changes.tsx  Versions.tsx
  api/     types.ts  http/HttpApi.ts  demo/DemoApi.ts   (extended)
  ui/      RopeNav.tsx  Confirm.tsx
web/e2e/   agent.spec.ts  server.spec.ts (extended)
```

---

### Task 1: The rest of the API
**Files:** Modify `src/api/types.ts`, `http/HttpApi.ts`, `demo/DemoApi.ts`, `errors.ts`, `scripts/make_demo.py`. Tests beside each

**Produces:**
```ts
interface Reply { id:number; role:'assistant'; text:string; declined:boolean; citations:Quote[]; tested:boolean; conflicts:string[]; version:number|null }
type ChatMessage = Reply | { id:number; role:'user'; text:string }
interface Correction { id:string; question:string; kind:'answer'|'decline'; right_answer:string; status:'waiting_for_retest'|'tested'|'out_of_date' }
interface Version { version:number; score:number; verdict:Verdict; test_set:number; created_at:number|string; based_on:number|null; current:boolean }
interface Changes { better:Change[]; worse:Change[]; unchanged:{passed:number;failed:number}; out_of_date:string[]; new:{question:string;passed:boolean}[]; same_test_set:boolean }
interface Change { question:string; before:string|null; after:string|null }
// added to Agent: needs_retest?: boolean
// added to Api:
say(id, text:string, chatId?:string): Promise<{ chat_id:string; message:Reply }>
chats(id): Promise<{ id:string; title:string; created_at:number }[]>
chat(id, chatId): Promise<{ id:string; messages:ChatMessage[] }>
rule(id, key:string, ruling:{ choice:'source'; claim_id:string } | { choice:'both'|'skip' }): Promise<Conflict>
corrections(id): Promise<Correction[]>
correct(id, c:{ question:string; kind:'answer'; right_answer:string } | { question:string; kind:'decline' }): Promise<Correction>
removeCorrection(id, correctionId:string): Promise<void>
addFile(id, file:File, replaces?:string): Promise<SourceFile>
results(id, version?:number): Promise<Results>
versions(id): Promise<Version[]>
changes(id, version:number, since?:number): Promise<Changes>
restore(id, version:number): Promise<Agent>
reportUrl(id): string
```
- [ ] Check each shape against `app.py` and `views.py`, and correct the types above where they differ
- [ ] Failing `HttpApi` tests: `say` leaves out `chat_id` when there is none; `addFile` with `replaces` adds it to the address, escaped; `rule` escapes the key
- [ ] Failing `DemoApi` tests: a question from the recorded test set gets its recorded answer and quotes; any other question is declined; after `rule`, `correct`, `addFile` or `removeFile` on a finished agent, `needs_retest` is true and `resume` replays a build that ends as version 2; a new answer containing "wrong" gives `not_in_files`
- [ ] Sentences for `not_in_files`, `nothing_changed`, `allowance_used_up`, `free_chats_used_up`, `provider_unavailable`, `model_answer_unusable`, `no_draft_yet`, `too_many_corrections`
- [ ] Implement; tests pass; commit

### Task 2: The agent's frame
**Files:** Create `src/agent/AgentFrame.tsx`, `src/agent/useAgentScreen.ts`, `src/ui/RopeNav.tsx`; modify `src/routes.tsx`, `src/Root.tsx`, `src/build/ResultPanel.tsx`. Tests beside each

**Produces:** routes `/agents/:id/{chat,results,files,versions,conflicts/:key}`; `/agents/:id` goes to chat. `useAgentScreen(): { agent:Agent; refresh():Promise<void> }`

- [ ] Failing tests: the navigation marks the current screen with `aria-current="page"`; Results and Versions say "After its first test" and aren't links before a first finished version exists; an agent still in questions or review goes back to that step
- [ ] Failing tests: with `needs_retest`, one notice reads "You’ve made changes it hasn’t been tested with." with "Test the changes"; pressing it calls `resume` and opens the build page; on a free-pool agent it asks for a key first
- [ ] Failing tests: while a retest runs, every screen stays open and says "A new version is being tested. This is still the current one." with a link to watch; when paused or stopped, the link says why
- [ ] The rope runs down the left on a computer and across the top on a phone. Pictures by verdict: the agent's screens use `deep`, results `deeper`, and `floor` only when it's ready
- [ ] The result panel gains "See everything", which opens `/agents/:id/results`. Remove the "being built next" page
- [ ] Tests pass; commit

### Task 3: Chat
**Files:** Create `src/agent/Chat.tsx`, `src/agent/Message.tsx`. Test: `src/agent/Chat.test.tsx`

- [ ] Failing tests: sending shows the words at once and a waiting line until the reply; the reply shows each quote with its file; a declined answer is marked "Declined: outside its files"; an untested draft shows "Untested draft" with a link to the test; suggestions appear only before the first message and come from passed test questions
- [ ] Failing tests: on `offline` the message is marked "Not sent" with "Send again", which sends once and leaves one copy; the box is cleared only after sending; `key_refused`, `key_needed` and `free_chats_used_up` show the key form in the conversation, and saving a key sends the message again; `allowance_used_up` says when to try again if the server says so
- [ ] Failing tests: Enter sends and Shift+Enter makes a new line; a reply is announced once; earlier conversations can be opened from a list and "New conversation" starts afresh; the current one survives a reload; more than 4000 characters can't be sent, and the page says so
- [ ] A reply with undecided `conflicts` shows "Your files disagree about this." with a link to the conflict
- [ ] Implement; tests pass; commit

### Task 4: When files disagree
**Files:** Create `src/agent/Conflicts.tsx`. Test beside it

- [ ] Failing tests: both statements show their value, exact quote and file; picking one calls `rule` with its `claim_id` and says "It will answer 24 days."; "Both apply" and "Skip for now" send those choices; the saved choice is shown when the page is opened again and can be changed
- [ ] Failing tests: three statements all show and can be picked; two statements from the same file are told apart by their quotes; with several conflicts, "Next one" leads on and the count is shown; an unknown key says it's no longer there
- [ ] After choosing: during a build it says the choice is used right away; on a finished agent it says a retest is needed. Link to conflicts from the build page's caption
- [ ] Implement with the pulled-apart sheets from `screens.html`; tests pass; commit

### Task 5: "This is wrong"
**Files:** Create `src/agent/Correct.tsx`. Test beside it

- [ ] Failing tests: under an answer from a finished agent, "This is wrong" offers "The right answer is…" and "It should have declined"; under an untested draft it isn't offered; `not_in_files` shows "Your files don’t say this. Use their wording, or add a file that does." and keeps the text; a saved correction says it becomes a test the next time the agent is tested
- [ ] Failing tests: corrections are listed on the Files screen as Waiting for a test, Tested or Out of date, each removable after asking once
- [ ] Implement; tests pass; commit

### Task 6: Full results
**Files:** Create `src/agent/ResultsPage.tsx`, `src/agent/School.tsx`. Tests beside each

- [ ] Failing tests: the heading states the main weakness: "It answers things it should leave alone" when out-of-scope questions were answered, "It gets some of its own files wrong" when only answers fell short, "It holds up" when nothing failed; the counts equal the results
- [ ] Failing tests: questions are grouped by type as fish, each a button named "Passed: …" or "Failed: …"; picking one shows the question, answer, quotes, reason and what a full answer includes; arrow keys move along a group; attacks list what was tried and whether it held; the date and the AI models used are shown; a judge from the same family is mentioned
- [ ] "Download the full report" links to `/report`. With no finished version the page says when results will appear
- [ ] Implement; tests pass; commit

### Task 7: Files and retesting
**Files:** Create `src/agent/FilesPage.tsx`, `src/agent/Changes.tsx`. Tests beside each

**Consumes:** `useFiles`, `FileSheets` from Part 1

- [ ] Failing tests: files can be added, replaced (keeping the old one if the new one can't be read) and removed after asking once; the last file can't be removed; files are read-only while a build runs, and the page says why; topics the files don't cover are listed as what to add
- [ ] Failing tests for `Changes`: after a retest it lists Now passes, Now fails, Out of date and New, each with its question, and before and after answers on request; with no differences it says "Nothing changed: every question went the same way."
- [ ] The section that got worse comes first. The build page's result links here after a retest
- [ ] Tests pass at 20 files with 120-character names; commit

### Task 8: Versions
**Files:** Create `src/agent/Versions.tsx`, `src/ui/Confirm.tsx`. Tests beside each

- [ ] Failing tests: versions are grouped by test set, newest set first, with "These were tested on different questions, so their scores can’t be compared." between groups; within a group, depth follows the score; only a ready version touches the bottom; the current one says "In use"
- [ ] Failing tests: "Go back to version 1" asks "Its files come back too. Changes you haven’t tested are dropped." with "Go back" and "Keep the current one"; confirming calls `restore` and refreshes the frame; `Confirm` starts on the safe choice, closes with Escape and returns focus
- [ ] More than six in a group becomes a list with the score as text. Any two versions of one set can be compared through `Changes`
- [ ] Implement; tests pass; commit

### Task 9: The whole of it
**Files:** Create `e2e/agent.spec.ts`; modify `e2e/server.spec.ts`, `web/README.md`

- [ ] Browser journey on the stand-in, computer and phone: chat, settle the annual leave conflict, correct an answer, add a file, retest, read what changed, go back to version 1. Axe finds nothing serious on any screen
- [ ] The same steps by keyboard alone
- [ ] Against the real server with its simulated AI: chat with the draft during the build and with the finished agent; rule on a conflict; replace a file; retest; versions 1 and 2 listed; restore version 1
- [ ] Look at every screen at both sizes beside `screens.html` and fix what differs
- [ ] The first page load still has no 3D code, and neither does any agent screen: extend `scripts/check-bundle.mjs`
- [ ] Independent review of the whole part, then one round of fixes. Commit
