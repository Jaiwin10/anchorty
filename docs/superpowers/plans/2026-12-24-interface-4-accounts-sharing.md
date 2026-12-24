# Interface Part 4: Sign-in, Your Helpers and Sharing

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** People sign in with Google and keep their work, find all their agents under "Your helpers", and share a tested one by link, on their website or with their own programs. Strangers see its proof page and chat with it.

**Asked for by the owner:** "build a proper working sign-in, 'Your helpers' and sharing next." The screens are in the approved spec and `docs/design/screens.html` (share, proof, public, agents, account, signin). "Your agents" is now called "Your helpers".

**Architecture:** Only `web/` changes; the server already has every route (docs/API.md: Sign-in, Sharing, Account). Visitors' pages never ask who is looking.

## Global constraints
As in parts 1 to 3. Also:
- The quoting warning comes before a link exists. Nothing is shared by default.
- Visitors never learn about the owner's key or limits beyond "try again later", and see file names only if the owner chose that.
- A key for programs is shown once, and never stored by the page.
- Signing out or deleting the account clears what this tab kept.
- A guest can always carry on as a guest. Where sign-in isn't set up, nothing offers it.

## Review focus
1. Sign-in cancelled, failed or expired; a guest's half-made agent before and after; a guest signing in from every place that offers it.
2. Two people on one computer: nothing of the first remains after signing out.
3. A link switched off, its agent deleted, the daily limit, going too fast, an unusable key: what the visitor reads.
4. An agent that isn't ready, was built for free, or is being retested while it's shared.
5. The embedded chat: no way to navigate the frame away, storage blocked by the browser, narrow frames.

## Tasks
- [ ] **1. API:** types, `HttpApi`, `DemoApi` for sign-in, sign-out, account, keys, share, program keys, proof, public chat
- [ ] **2. Sign-in:** dialog, header, guest note, what comes back in `sign_in=`
- [ ] **3. Account:** keys, free build, sign out, delete
- [ ] **4. Your helpers:** hanging by progress, a searchable list above eight, delete, carry on with a half-made one
- [ ] **5. Share:** the switch and its warning, link, proof details, daily limit, website, programs
- [ ] **6. For visitors:** proof page and public chat, also embedded
- [ ] **7. Whole journeys** in the browser, on the real server with a stand-in for Google; independent review; one round of fixes
