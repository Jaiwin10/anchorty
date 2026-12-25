# Hosting Anchorty

One container runs everything: the web API and, beside it, a build worker that is restarted if it dies. It needs a host that
can run a Docker image with a **persistent disk** and about 3 GB of memory (reading a scanned page needs almost 1 GB for a moment). Run a single container: SQLite and the request
limits assume one web process.

## Before launch
1. **Domain with https.** Put the container behind a reverse proxy or a platform that provides certificates.
2. **Secret key.** Protects saved AI keys. Create one and keep a copy somewhere safe; if it is lost, everybody has to enter
   their AI keys again.
   ```bash
   docker run --rm anchorty python -m anchorty.cli secret-key
   ```
3. **Google sign-in.** In Google Cloud Console, create an OAuth client of type *Web application* with the redirect address
   `https://YOUR-DOMAIN/api/v1/auth/google/callback`. Without it, people can only work as guests.

## Run it
```bash
docker build -t anchorty .
```
```bash
docker run -d --name anchorty --restart unless-stopped -p 8000:8000 -v anchorty-data:/data --env-file hosted.env anchorty
```

`hosted.env`:

| Variable | Needed | Meaning |
|---|---|---|
| `ANCHORTY_PUBLIC_URL` | yes | `https://YOUR-DOMAIN`, exactly as visitors see it |
| `ANCHORTY_SECRET_KEY` | yes | from step 2. Never store it on the data disk |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | for sign-in | from step 3 |
| `ANCHORTY_TRUSTED_PROXIES` | behind a proxy | how many proxies add to `X-Forwarded-For`, usually `1`. If it is missing, all visitors count as one address and soon hit the guest limit |
| `ANCHORTY_BUILD_SLOTS` | no | builds at the same time, default 2 |
| `ANCHORTY_FREE_BUILDS_PER_DAY` | no | builds a day on **your** key, one per signed-in person ever. Default 0: you pay for nothing |
| `ANCHORTY_FREE_CHATS_PER_DAY` | no | messages a day per person on **your** key, with example agents and free-built ones. Default 0 |
| `ANCHORTY_LLM_PROVIDER` and that provider's key | for free use | which of your keys pays, e.g. `gemini` with `GEMINI_API_KEY` |
| `ANCHORTY_FETCH_PROXY` | no | only if the server cannot reach the internet directly: the proxy for reading web pages. It must block private addresses itself |
| `ANCHORTY_RUN_TOKEN_BUDGET` | no | most tokens one build may use, default 400000. Together with the free builds this caps your daily bill |

Mounted volumes must be writable by user id 10001.

## Looking after it
- **Health:** `GET /api/v1/health`.
- **Updates:** stop, rebuild and start again. Unfinished builds continue where they were.
- **Backups:** everything is in `/data`. Stop the container or use `sqlite3 anchorty.db ".backup ..."`; copying a live
  database file can produce a broken copy. The secret key is not in there, so back it up separately.
- **Visitors' words:** conversations on public links are deleted after 30 days, messages in an agent's inbox after 90.
- **Guests:** their work is deleted after 24 hours, automatically.
- **A stuck build:** a job whose worker is gone is taken over after 45 seconds, and given up after five attempts.

## What is not covered
Rate limits are per process and reset on restart. There is no protection against large attacks; put a service such as
Cloudflare in front if you expect them. Uploaded files are not encrypted on disk beyond what your host provides.

## Licence
Anchorty is MIT licensed (see [LICENSE](../LICENSE)). Its dependencies keep their own licences.
