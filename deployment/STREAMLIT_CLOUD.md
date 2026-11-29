# Deploying ANCHORTY on Streamlit Community Cloud

The repository is deployment-ready: the entry point is `app.py`, dependencies are in `requirements.txt` (no PyTorch),
and the theme is in `.streamlit/config.toml`. The hosted app uses **Groq** for all model calls. Ollama runs on your own
machine and is not reachable from the cloud.

## One-time steps (need your Streamlit / GitHub login)

1. Open https://share.streamlit.io and sign in with the GitHub account that owns `Jaiwin10/anchorty`.
   Because the repository is private, grant Streamlit access to private repositories when asked.
2. Click **Create app**, then deploy from GitHub. The *app* can be public or private; the code stays private either way.
   - Repository: `Jaiwin10/anchorty`
   - Branch: `main`
   - Main file path: `app.py`
   - App URL: choose a subdomain, e.g. `anchorty`
3. Open **Advanced settings**:
   - Python version: **3.12**
   - Secrets — paste this TOML:
     ```toml
     GROQ_API_KEY = "your-groq-key"
     ANCHORTY_LLM_PROVIDER = "groq"
     ANCHORTY_FALLBACK_PROVIDER = "none"
     ANCHORTY_RUN_TOKEN_BUDGET = "350000"
     ANCHORTY_ENABLE_TOURNAMENT = "false"
     ```
     The tournament is the costliest stage and rarely changes the outcome (see `demos/README.md`); with it off,
     a hosted build fits comfortably inside Groq's free daily quota.
     `deployment/secrets.toml.example` lists every optional key.
4. Click **Deploy**. The first build installs dependencies (a few minutes). The first page load downloads the
   80 MB embedding model and imports the two demo agents into the library.

## What to expect

| Concern | Behaviour on Community Cloud |
|---|---|
| Model provider | Groq only. `ANCHORTY_FALLBACK_PROVIDER = "none"` avoids a pointless attempt to reach a local Ollama |
| Storage | Ephemeral. Every cold start re-seeds the library from `demos/`. Agents built in the cloud are lost on restart, so export them as bundles from the Library page |
| Vector store | ChromaDB persists inside the container for its lifetime. If it cannot start, the app falls back to the in-memory NumPy store and logs a warning |
| Long builds | A factory run continues in a background thread while the browser tab is open; the page shows live stage progress |
| Health | Overview and Settings show provider reachability; "Re-check connections" refreshes it |

## Verifying a deployment
1. Overview loads, shows `groq` as reachable, and lists two demo agents under *Recent agents*.
2. Agent Runtime: pick the HR agent and ask *"How many days of annual leave do shore staff get?"*. Expect an answer with
   a citation to `leave_policy.pdf`.
3. Undertow: the knowledge graph renders and the predicted-vs-actual table is populated.
4. Optional (uses Groq tokens): Create Agent → *Use a bundled demo folder* → *Run unattended*.

## Updating
Every push to `main` redeploys automatically. Secrets can be edited in the app's **Settings → Secrets** panel.
