# Anchorty web app

React, TypeScript and Vite. The design is in [docs/superpowers/specs/2026-12-24-interface-design.md](../docs/superpowers/specs/2026-12-24-interface-design.md), the API in [docs/API.md](../docs/API.md).

## Run it
With the real server, from the repository root:
```bash
pip install -r requirements-server.txt
```
```bash
npm --prefix web install
```
```bash
npm --prefix web run build
```
```bash
PYTHONPATH=src python -m anchorty.cli serve
```
Then open http://localhost:8000. While changing the interface, run `npm --prefix web run dev` as well and use http://localhost:5173, which passes API calls on to port 8000.

## Try it without a server or an AI key
Run `npm run dev` in `web/` and open http://localhost:5173/new?scenario=hr. It replays a recorded build whatever you type. `&speed=4` makes it faster, `?scenario=off` goes back to the real server.

| Scenario | Shows |
|---|---|
| `hr` | A build that ends "not ready" |
| `procurement` | Questions, review and a build that ends "ready, with caveats" |
| `nokey` | A visitor without an AI key |
| `queued` | A build waiting its turn |
| `paused`, `budget`, `failed` | Builds that stop halfway |
| `offline` | A lost connection |
| `showcase` | Agents with a past: visitors, messages, web pages, tries with other AI models. Start at http://localhost:5173/agents/show-hr/visitors?scenario=showcase |

A file with "scan" in its name counts as unreadable, a photo as a page to be read when the build starts. The recordings come from `scripts/make_demo.py`.

## Check it
- `npm test` and `npm run typecheck`
- `npm run e2e`: browser tests. Pictures of every build state are left in `test-results/look/`.
- `REAL_SERVER=1 PYTHON=path/to/python npm run e2e`: also runs the journey against the real server with a simulated AI.

## How it fits together
- `src/api/`: the server's shapes, the real client and the stand-in. Screens only know the `Api` interface.
- `src/create/`: describe, questions, review.
- `src/build/`: `buildState.ts` turns events into the state of a build. The words and the sea both come from that state, so neither can show something the server didn't report.
- `src/agent/`: chat, conflicts, results, files, versions, sharing, visitors and other AI models, inside `AgentFrame`.
- `src/public/`: what people outside see, the proof page and the public chat.
- `src/scene/`: the 3D sea, loaded only on the build page.
- `src/ui/`, `src/look/`: shared pieces, colours, fonts and the felt texture.

## Pictures
The felt creatures and waves in `public/art/` are drawn by code in `scripts/art/`, with the same felt as the 3D sea. To change one, edit `creatures.ts`, run `npm run dev`, and in another terminal:
```bash
node scripts/art/render.mjs crab lighthouse
```
Without names it draws all of them.

## A preview without a server
`npx vite build -c scripts/preview/vite.config.ts` writes the real screens with the `showcase` content to `dist-preview/`, as plain files that work at any address.

## Home page and speed
Add `?fps` to any address to see frames per second, how much detail the 3D scene has settled on and which graphics card draws it. The scene lowers its own detail when frames come slowly. `npm run build` fails if the first load has more than 170 kB of script or 300 kB of pictures, or any 3D code.

The answers and scores on the home page are in `src/home/tested.json`, written from the recorded demos by `scripts/make_demo.py`.
