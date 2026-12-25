# Hosting Anchorty

One package holds everything: the interface, the web API and, beside it, a build worker that is restarted if it dies. It needs
a server with Docker, a **persistent disk** and about 3 GB of memory (reading a scanned page needs almost 1 GB for a moment).
Run a single copy: SQLite and the request limits assume one web process.

## Before launch
1. **Domain.** Point its A record (and AAAA, if the server has IPv6) at the server. Ports 80 and 443 must be open.
2. **Google sign-in.** In Google Cloud Console, create an OAuth client of type *Web application* with the redirect address
   `https://YOUR-DOMAIN/api/v1/auth/google/callback`. Without it, people can only work as guests. Google also asks for the address of your
   privacy page: `https://YOUR-DOMAIN/privacy`.
3. **Privacy and terms.** Read `/privacy` and `/terms` and make sure they are true for your site and fit the law where you are;
   they are plain descriptions of what the software does, not legal advice.

## Run it
On the server, in a copy of this repository:
```bash
cp hosted.env.example hosted.env
```
Fill in `hosted.env`, then:
```bash
docker compose --env-file hosted.env up -d --build
```
This builds and starts Anchorty, with Caddy in front of it, which fetches and renews the https certificate by itself.
The same command installs an update after `git pull`.

### On a platform that brings its own https
Use the `Dockerfile` alone: port 8000, a persistent disk at `/data` writable by user id 10001, and these variables. Set
`ANCHORTY_PUBLIC_URL` and `ANCHORTY_TRUSTED_PROXIES` too, which `compose.yaml` otherwise does.

## Settings
| Variable | Needed | Meaning |
|---|---|---|
| `DOMAIN` | with compose | your web address, without `https://` |
| `ANCHORTY_PUBLIC_URL` | without compose | `https://YOUR-DOMAIN`, exactly as visitors see it |
| `ANCHORTY_SECRET_KEY` | yes | protects saved AI keys. Make one with `openssl rand -base64 32 \| tr '+/' '-_'`. Never store it on the data disk, and keep a copy somewhere safe; if it is lost, everybody has to enter their AI keys again |
| `ANCHORTY_OPERATOR_NAME`, `ANCHORTY_OPERATOR_CONTACT` | before opening to the public | your name and a public email address, shown to everyone on `/privacy` and `/terms` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | for sign-in | from step 2 |
| `ANCHORTY_TRUSTED_PROXIES` | without compose, behind a proxy | how many proxies add to `X-Forwarded-For`, usually `1`. If it is missing, all visitors count as one address and soon hit the guest limit |
| `ANCHORTY_BUILD_SLOTS` | no | builds at the same time, default 2 |
| `ANCHORTY_FREE_BUILDS_PER_DAY` | no | builds a day on **your** key, one per signed-in person ever. Default 0: you pay for nothing |
| `ANCHORTY_FREE_CHATS_PER_DAY` | no | messages a day per person on **your** key, with example agents and free-built ones. Default 0 |
| `ANCHORTY_LLM_PROVIDER` and that provider's key | for free use | which of your keys pays, e.g. `gemini` with `GEMINI_API_KEY` |
| `ANCHORTY_FETCH_PROXY` | no | only if the server cannot reach the internet directly: the proxy for reading web pages. It must block private addresses itself |
| `ANCHORTY_RUN_TOKEN_BUDGET` | no | most tokens one build may use, default 400000. Together with the free builds this caps your daily bill |

## Looking after it
- **Health:** `GET /api/v1/health`. **Log:** `docker compose --env-file hosted.env logs -f anchorty`.
- **Updates:** run the start command again. Unfinished builds continue where they were.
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
