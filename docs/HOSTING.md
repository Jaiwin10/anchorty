# Hosting Anchorty

One package holds everything: the interface, the web API and, beside it, a build worker that is restarted if it dies. It needs
a server with Docker, a **persistent disk** and about 3 GB of memory (reading a scanned page needs almost 1 GB for a moment).
Run a single copy: SQLite and the request limits assume one web process.

There are two ways: [Railway](#the-easy-way-railway) needs no command line and brings a web address, https and updates.
[A server of your own](#a-server-of-your-own) has a fixed price and is entirely yours.

## The easy way: Railway
[Railway](https://railway.com) builds Anchorty from GitHub and runs it. In December 2026 a trial of 30 days needed no credit
card; after that the Hobby plan costs $5 a month and includes $5 of use. Our estimate for Anchorty is $1.50 a month while nobody is
there and $4 with light use, from its measured memory and processor time at Railway's prices ($10 per GB, $20 per processor a month).

1. Sign in with the GitHub account that has this repository. If Railway calls it a *limited* trial, verify the account at
   [railway.com/verify](https://railway.com/verify), or the server cannot reach the AI companies.
2. **New Project**, **GitHub repo**, pick this repository, then **Add variables**:

   | Variable | Value |
   |---|---|
   | `ANCHORTY_SECRET_KEY` | at least 32 random characters, for example from a password manager. Keep a copy: without it, everybody has to enter their AI keys again |
   | `ANCHORTY_OPERATOR_NAME` | your name or your company's. Everyone can see it |
   | `ANCHORTY_OPERATOR_CONTACT` | a public email address. Everyone can see it |

3. Right-click the empty canvas, **Volume**, choose the service and enter the mount path `/data`. Everything people make is kept there.
4. In the service, **Settings**, **Networking**, **Generate Domain**.
5. Press **Deploy**. If something is missing, the deploy log says what.
6. For signing in with Google, do [this](#google-sign-in) and add its two variables.
7. Set a spending limit under [Usage](https://railway.com/workspace/usage), and a daily schedule on the service's **Backups** tab.

Every merge into the main branch is then installed by itself, with a pause of a few seconds. The trial has 1 GB of memory and a
disk of 0.5 GB: enough to try everything except large scans. With a domain of your own, also set `ANCHORTY_PUBLIC_URL`.

## A server of your own
It needs Docker and a domain. Point the domain's A record (and AAAA, if the server has IPv6) at the server, and open the ports 80
and 443. On the server, in a copy of this repository:
```bash
cp hosted.env.example hosted.env
```
Fill in `hosted.env`, then:
```bash
docker compose --env-file hosted.env up -d --build
```
This builds and starts Anchorty, with Caddy in front of it, which fetches and renews the https certificate by itself.
The same command installs an update after `git pull`.

### Any other platform with its own https
Use the `Dockerfile` alone, with a persistent disk at `/data`. It listens on port 8000, or on `PORT` if the platform sets it. Set
`ANCHORTY_PUBLIC_URL`, and `ANCHORTY_TRUSTED_PROXIES` or `ANCHORTY_VISITOR_HEADER`.

## Google sign-in
Without it, people can only work as guests, and nobody can share. In the Google Cloud Console, create an OAuth client of type *Web
application* with the redirect address `https://YOUR-DOMAIN/api/v1/auth/google/callback`. Google also asks for the address of your
privacy page: `https://YOUR-DOMAIN/privacy`.

## Before you open it to everyone
Read `/privacy` and `/terms` and make sure they are true for your site and fit the law where you are. They are plain descriptions of
what the software does, not legal advice.

## Settings
| Variable | Needed | Meaning |
|---|---|---|
| `DOMAIN` | with compose | your web address, without `https://` |
| `ANCHORTY_PUBLIC_URL` | without compose or Railway | `https://YOUR-DOMAIN`, exactly as visitors see it |
| `ANCHORTY_SECRET_KEY` | yes | protects saved AI keys. Any random text of at least 32 characters. Never store it on the data disk, and keep a copy somewhere safe; if it is lost, everybody has to enter their AI keys again |
| `ANCHORTY_OPERATOR_NAME`, `ANCHORTY_OPERATOR_CONTACT` | before opening to the public | your name and a public email address, shown to everyone on `/privacy` and `/terms` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | for sign-in | from [Google sign-in](#google-sign-in) |
| `ANCHORTY_TRUSTED_PROXIES` | without compose, behind a proxy | how many proxies add to `X-Forwarded-For`, usually `1`. If it is missing, all visitors count as one address and soon hit the guest limit |
| `ANCHORTY_VISITOR_HEADER` | no | instead of the above: the header in which the platform writes the visitor's address, if it overwrites what visitors send. Set by itself on Railway (`X-Real-IP`) |
| `PORT` | no | the port to listen on, default 8000 |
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
- **A full disk:** uploads are refused (`storage_full`) once less than a tenth of the disk is free, or less than 500 MB on a large one.
- **A stuck build:** a job whose worker is gone is taken over after 45 seconds, and given up after five attempts.

## What is not covered
Rate limits are per process and reset on restart. There is no protection against large attacks; put a service such as
Cloudflare in front if you expect them. Uploaded files are not encrypted on disk beyond what your host provides.

## Licence
Anchorty is MIT licensed (see [LICENSE](../LICENSE)). Its dependencies keep their own licences.
