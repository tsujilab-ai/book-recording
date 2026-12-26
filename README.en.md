[日本語](./README.md) | **English**

# book-recording

A personal web app for managing your reading history effectively and boosting reading motivation.

## Tech stack

- **Next.js 16** (App Router, Turbopack)
- **React 19**
- **Tailwind CSS v4**
- **shadcn/ui** (base-ui based)
- **Drizzle ORM** + **Supabase Postgres**
- **Supabase Auth** (`@supabase/ssr`) — Email magic link
- **Vercel** as the deployment target

## Features

| Endpoint / Page | Role |
|------------------------|------|
| `/` | Landing page |
| `GET /api/books/lookup?isbn=xxx` | Bibliographic lookup via openBD → Google Books fallback |
| `/login` | Log in with an Email magic link |
| `/auth/callback` | Supabase OAuth callback |
| `/books` | Your bookshelf list (auth required) |
| `/books/new` | Enter ISBN → preview → register |
| `/books/[isbn]` | Edit bibliography and reading log (★ / review / public toggle / dates) |
| `/import` | Bulk import from Kindle's `My Clippings.txt` or an Amazon notebook JSON export |

## Directory layout

```
src/
├── app/
│   ├── (app)/               # App shell with nav (route group)
│   │   ├── books/           # list / register / detail
│   │   ├── import/          # Kindle highlight import page
│   │   └── layout.tsx       # Shared layout with sticky nav header
│   ├── api/books/lookup/    # Bibliographic lookup API
│   ├── auth/callback/       # Supabase auth callback
│   ├── login/               # login page
│   └── page.tsx             # Landing page
├── components/
│   ├── nav-header.tsx       # App navigation
│   └── ui/                  # shadcn/ui components
├── db/
│   ├── index.ts             # Drizzle client (Lazy Proxy)
│   └── schema.ts            # books / reading_logs / highlights
├── lib/
│   ├── auth.ts              # requireUserId() helper
│   ├── books/               # openBD / Google Books / ISBN normalization
│   ├── import/              # import pipeline
│   │   ├── types.ts         # intermediate-representation schema (zod)
│   │   └── parsers/
│   │       ├── amazon-notebook.ts   # Amazon notebook JSON (Strict / Lenient)
│   │       └── my-clippings.ts      # Kindle My Clippings.txt (Strict / Lenient)
│   ├── supabase/            # server / client / middleware
│   └── utils.ts             # cn utility
└── middleware.ts            # auth guard
drizzle/                     # migrations
public/bookmarklet/          # Kindle Web Notebook extraction bookmarklet
docs/import/                 # DOM-structure investigation notes for import paths
tests/                       # Vitest unit tests + fixtures
vitest.config.ts             # Vitest config
```

## Setup

```bash
# 1. Install dependencies
npm install

# 2. Fill in environment variables
cp .env.example .env.local
#   - NEXT_PUBLIC_SUPABASE_URL          (Supabase Settings → API)
#   - NEXT_PUBLIC_SUPABASE_ANON_KEY     (Supabase Settings → API → anon public)
#   - DATABASE_URL                       (Supabase Settings → Database → Transaction pooler)

# 3. Supabase Auth configuration
#   - Authentication → Providers → Email: enable it (on by default)
#   - Authentication → URL Configuration → Site URL: http://localhost:3000
#                                          Add http://localhost:3000/** to Redirect URLs

# 4. Apply the DB schema
npm run db:push

# 5. Start the dev server
npm run dev
```

Once it opens, send a magic link from `/login`, click the link in the email, then register an ISBN at `/books/new`.

## Scripts

| Command | Purpose |
|---------|------|
| `npm run dev` | Dev server (Turbopack) |
| `npm run build` | Production build |
| `npm run start` | Start production |
| `npm run lint` | ESLint |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test` | Vitest (single run) |
| `npm run test:watch` | Vitest watch mode |
| `npm run test:coverage` | Vitest + v8 coverage |
| `npm run db:generate` | Generate migrations from the schema |
| `npm run db:push` | Push the schema directly to the DB (for early development) |
| `npm run db:migrate` | Apply migrations |
| `npm run db:studio` | Inspect the DB with Drizzle Studio |
| `npm run sync` | Import e-book highlights (Kindle / Kobo / CSV) and rebuild the dashboard (one-command sync) |
| `npm run export:obsidian` | Idempotently merge Kindle highlights into Obsidian reading notes |
| `npm run dashboard` | Aggregate Obsidian reading notes into dashboards (md + HTML) |
| `npm run test:dashboard` | Tests for the dashboard tooling (Python) |

### E-book → Obsidian sync (`npm run sync`)

Supported inputs: Kindle `My Clippings.txt` or an Amazon notebook JSON export (bookmarklet output);
Rakuten Kobo's on-device `.kobo\KoboReader.sqlite` (opened read-only, Node 22+);
and a generic CSV with the header `Highlight,Title,Author,Note,Location,Date` (same as Readwise's CSV import;
pass it with `--input`, it is never auto-selected).

Merges the highlights
into `【本】<title>.md` notes in your Obsidian vault. Existing hand-written notes are left
untouched — only the managed section wrapped in `<!-- kindle-highlights:start/end -->` is
appended to. Each highlight is deduped via a `<!-- kh:hash -->` marker, so re-running the
command never duplicates entries.

```bash
npm run sync                 # auto-detect input and output, then rebuild the dashboard
npm run sync -- --dry-run    # preview the diff without writing
# explicit paths still work
npm run export:obsidian -- --input "My Clippings.txt" --out "<your vault's reading folder>"
```

- **Input auto-detection** (when `--input` is omitted): uses the **newest** of
  - `documents\My Clippings.txt` on a USB-connected Kindle (models that mount as a drive)
  - `.kobo\KoboReader.sqlite` on a USB-connected Kobo
  - `My Clippings*.txt` and `kindle-export-*.json` (bookmarklet output) in Desktop / Downloads
  - For newer Kindles that don't mount as a drive, copy `My Clippings.txt` to Desktop via Explorer first
- **Output auto-detection** (when `--out` is omitted): checks `OBSIDIAN_BOOKS_DIR`, then inside `OBSIDIAN_VAULT`,
  then vaults under Desktop / Documents, and picks **the folder with the most `【本】` notes** — so moving the
  reading folder inside the vault doesn't break anything (it stops instead of guessing on a tie)
- **Dashboard**: rebuilt only on a machine that has `tools/dashboard/insight.md` (local-only). Elsewhere it is
  skipped so a version missing the insight section doesn't spread to other machines via Obsidian Sync

### Reading dashboard

Analyzes the vault's reading notes (frontmatter + Kindle highlights) and writes two dashboards
back into the vault: genre distribution, recurring highlight themes, quarterly trends, top-10
most-highlighted books, and a daily-rotating "quote of the day".

- `読書ダッシュボード.md` — rendered natively inside Obsidian via Mermaid (no plugins; light/dark friendly)
- `読書ダッシュボード.html` — rich browser version with hover tooltips

```bash
npm run dashboard   # reading folder auto-detected by the same rule (pin it with OBSIDIAN_BOOKS_DIR)
```

Run it daily (e.g. via Task Scheduler) to rotate the quote of the day — the pick is seeded by
the date, so re-runs on the same day are idempotent.

## Implementation phases

> **Direction change (2026-07)**: the Obsidian vault is now the canonical store, operated with a
> Bases bookshelf + generated dashboards. Remaining Supabase-dependent work in Phases 1/2 is
> frozen (to be resumed if web publishing / mobile access becomes desirable).

| Phase | Content | Status |
|-------|------|------|
| **Phase 1** | ISBN registration → lookup → list/detail → ★/review + Auth | ✅ Code complete / ❄️ Frozen (pending Supabase connection) |
| **Phase 2** | Kindle bulk import (`My Clippings.txt` parser + `/import` UI) | ✅ UI complete / ❄️ DB upsert frozen |
| Phase 3 | LinkedIn post draft generation / streaks | Not started |
| Phase 4 | OGP images / public pages / genre radar | Not started |
| Phase 5 (optional) | Obsidian / MCP integration / external publication (D-Gmail integration) | Not started |

## License

A reading-record app intended for personal use. Released under the [MIT License](./LICENSE).
