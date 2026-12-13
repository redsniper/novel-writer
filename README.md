# 砚边 · Novel Writer

A local-first desktop studio for writing a complete novel with an AI director.
The interface is Chinese by default; each project can be written in Chinese or English.

The workflow is deliberately gated:

1. **创意** — collect the idea and clarify world, genre, tone, POV, audience and length.
2. **梗概** — story overview, five-act narrative structure and a usable style guide.
3. **人物** — cast, relationships, wants/needs/wounds and arcs.
4. **章纲** — chapter plan with storylines, setups and payoffs, validated for conflicts.
5. **正文** — chapter-by-chapter drafting with a compact continuity ledger.
6. **校对** — whole-book consistency audit, per-chapter line edit, accept/reject.
7. **发布** — export TXT, PDF or EPUB 3 and save it wherever you like.

No stage advances without your confirmation. Every artifact is stored locally under
`.temp/sessions/<session_id>/`; only model requests leave the machine.

Two project-level writing settings are optional and can be left empty:

- **负向清单** — forbidden words, phrases and writing techniques. Entries are injected into
  chapter/proofread prompts; banned words and phrases are also checked mechanically after
  generation and during the whole-book audit.
- **场景参考样本** — short samples for specific scenes (for example a rainy goodbye or a
  two-person confrontation). The chapter writer picks at most two of the most relevant
  samples as craft references and is explicitly told not to copy them.

Open **写作约束** in the workspace top bar (or from the ideas stage) to manage both. Empty lists
have no effect on the existing workflow.

Every model call is also metered. Input, output, cached-input and cache-miss tokens, wall-clock
duration and the stage that caused the call are appended to the project's `usage.jsonl`, written
to the backend log as a structured `llm_call` line, and pushed live to the workspace. The
**用量** chip in the top bar shows the running total for the current book; it opens a per-stage
ledger with cache-hit rate and recent calls. Demo mode estimates tokens from character counts
and marks them **估算**.

![书桌](docs/screenshots/library.jpg)

More views: [人物工作台](docs/screenshots/characters.jpg) · [校对](docs/screenshots/proofread.jpg) ·
[付梓](docs/screenshots/publish.jpg) · [真实验收作品](docs/screenshots/real-workspace.jpg).

## Stack

- **Backend**: Python 3.12, [AgentScope 2.0.12](https://docs.agentscope.io/en/versions/2.0.12),
  FastAPI, Uvicorn; model `deepseek-v4-pro` through the official DeepSeek API.
- **Desktop**: Electron 30 + React 19 + TypeScript + Vite.
- **Persistence**: canonical JSON artifacts plus an llm-wiki-style `SCHEMA.md` / `index.md` /
  `log.md` / linked `wiki/` projection.
- **Exports**: standard-library ZIP/XHTML for EPUB 3, ReportLab for CJK PDF, UTF-8 TXT.

See [`docs/DESIGN.md`](docs/DESIGN.md) for the full architecture, API, data model and security
notes, [`docs/PHASES.md`](docs/PHASES.md) for the delivery plan, [`docs/REVIEW.md`](docs/REVIEW.md)
for the independent review and fixes, and [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) for the
acceptance record.

## Prerequisites

- macOS (tested on macOS 12.7, Intel).
- Python 3.12 (the repo's `.venv` is already set up; 3.14 currently fails on an x86_64
  `cryptography` source build).
- Node.js 20+ (tested with Node 24).
- A DeepSeek API key. The app never stores credentials in the repository.

## Setup

Dependencies are already installed in `.venv` and `desktop/node_modules` on this machine.
For a fresh checkout:

```bash
# Python 3.12 environment
uv python install 3.12
uv venv --python 3.12 .venv
.venv/bin/pip install -r backend/requirements.txt

# Node environment (project-local)
cd desktop
export ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/
npm install --include=dev   # a global npm omit=dev is overridden explicitly
cd ..
```

Package sources are configured for mainland China mirrors: pip uses the Tsinghua index,
npm uses `registry.npmmirror.com`, and the Electron binary uses the npmmirror mirror
(`desktop/.npmrc`).

### API key

Use the external key file — do not create a key file inside this repository:

```bash
# default development location (also the path used for the acceptance run)
~/.deepseek-api-key.txt

# or point at any external file
export DEEPSEEK_API_KEY_FILE=/absolute/path/to/key.txt

# or inject it into the environment
export DEEPSEEK_API_KEY=...
```

Resolution order is `NOVEL_WRITER_API_KEY`, `DEEPSEEK_API_KEY`, `NOVEL_WRITER_API_KEY_FILE`,
`DEEPSEEK_API_KEY_FILE`, then `~/.deepseek-api-key.txt`. Errors are redacted before being
written to a session log.

## Run

```bash
cd desktop
npm run dev
```

`npm run dev` starts Vite and Electron; Electron owns the Python sidecar, picks a free
loopback port, generates a per-launch bearer token, and waits for `/health` before opening
the window. The backend log is at `.temp/logs/backend.log`.

Production-style local run:

```bash
cd desktop
npm run build
npm start
```

Backend-only development/demo (deterministic, no network, no key required):

```bash
.venv/bin/python -m backend.app.main --port 8765 --fake-llm
```

Then open `http://127.0.0.1:8765/docs` only if you are working on the API, not for normal
use.

### Demo mode

Set `NOVEL_WRITER_FAKE_LLM=1` when launching the app (or pass `--fake-llm` to the backend)
to run the entire seven-stage loop against a deterministic local story. Demo mode is for UI
development and blackbox tests; it never calls a model and never spends tokens.

## Tests

```bash
# Backend unit + integration (deterministic fake model, no network)
.venv/bin/pytest

# Renderer type check + Vitest
cd desktop
npm test
npm run build

# Real-API smoke (one structured call; skipped if no external key is present)
.venv/bin/python scripts/smoke_real.py

# Full Electron blackbox: create → all stages → proofread → EPUB saved to disk
cd desktop
npm run blackbox
```

The blackbox test creates all temporary sessions, profiles and screenshots under
`.temp/blackbox/`; nothing is left in the repository tree.

## Project data

```
.temp/sessions/<session_id>/
├── state.json                 # canonical stage/status metadata and brief
├── SCHEMA.md                  # llm-wiki schema for this novel
├── index.md                   # catalog of every artifact and wiki page
├── log.md                     # append-only generation/edit/approve/export log
├── usage.jsonl                # per-call token usage ledger (input/output/cache)
├── raw/brief-seed.md          # immutable first idea
├── raw/conversation/          # chat transcript for UI replay
├── artifacts/                 # overview.json, characters.json, outline.json, audit.json
│   └── guidance.json          # optional negative list + scene reference samples
├── chapters/ch-001.json       # prose + summary + continuity facts
├── chapters/ch-001.proof.json # line-edited revision and issues
├── wiki/                      # linked human-readable projection
│   └── guidance.md            # projected when optional guidance is set
└── exports/                   # txt / pdf / epub
```

JSON artifacts are canonical. Wiki pages are regenerated atomically and validated by a lint
pass (frontmatter, two-way links, index completeness). Resume reconstructs a fresh agent
context from these files rather than replaying a long chat history.

## Security and privacy

- The Python sidecar binds `127.0.0.1` only; every API route except `/health` requires the
  per-launch bearer token.
- Electron uses `contextIsolation`, `sandbox`, `nodeIntegration: false`, a preload bridge
  with only save/open helpers, and a strict-ish CSP.
- The preload exposes the launch token to the renderer, but not arbitrary filesystem or shell
  access. Export saving is constrained to the project `exports/` directory.
- No keys are logged or persisted. `sanitize_error` redacts credential-looking strings.
- Code review includes a confidential-content check: keys, tokens, passwords, private keys and
  personal data must live in environment variables, an external key file, or ignored `.temp/`
  files — never in tracked source, docs, tests, screenshots, commit messages or git history.
- The Chromium sandbox is disabled **only** when `DSH_SESSION_ID` is present (agent
  development harness) or `NOVEL_WRITER_NO_SANDBOX=1`; a normal packaged app keeps it on.
  Electron profile/cache data lives in `.temp/electron/`, not `~/Library`.

## Known limits

- One generation job per project at a time. A process crash mid-job is marked
  `interrupted`; the last committed artifact remains intact.
- PDF uses the built-in ReportLab CJK CID font (`STSong-Light`). It renders on the tested
  host, but a production app that needs embedded fonts should ship a licensed CJK font.
- App packaging (`.dmg`/notarization) is not part of this delivery; `npm run dev` /
  `npm start` is the supported desktop run path.
- The project is intentionally local and single-user; there is no cloud sync or collaboration.

## Repository map

```
backend/app/         FastAPI service, domain, AgentScope runtime, jobs, exports, tests
desktop/             Electron main/preload + React renderer + styles
docs/                design, phases, acceptance
scripts/             bootstrap, smoke, blackbox, test helpers
.temp/               ignored runtime data (sessions, logs, profiles, screenshots)
```

## License

Released under the [MIT License](LICENSE). © 2026 redsniper.
