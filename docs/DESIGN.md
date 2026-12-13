# Novel Writer — Implementation Design

Status: approved for implementation (product choices confirmed 2026-11-22)
Scope: complete six-step novel creation loop, local-first Electron desktop app.

## 1. Product definition

Novel Writer is a local desktop studio for writing a complete novel with an AI director. It is
not a single-shot generator. The user and the agent build a project through seven gated stages:

| # | Stage | Chinese UI | Output |
|---|-------|------------|--------|
| 1 | Ideas | 创意 | story brief + open questions |
| 2 | Overview | 梗概 | premise, synopsis, narrative structure, style guide |
| 3 | Characters | 人物 | cast, relationships, arcs |
| 4 | Outline | 章纲 | five-act chapter plan, storylines, foreshadowing matrix |
| 5 | Chapters | 正文 | chapter prose + per-chapter memory |
| 6 | Proofread | 校对 | consistency report + revised chapters |
| 7 | Publish | 发布 | TXT / PDF / EPUB |

The UI is Chinese by default. Each project stores its writing language (default `zh-CN`); the
same pipeline supports `en` projects.

Product principles:

- **Review gates are explicit.** Nothing advances because the model says it is done. The user
  approves each stage, and the backend validates prerequisites.
- **The manuscript owns the session.** Resuming a project reconstructs context from persisted
  artifacts, never from a replayed chat transcript. This keeps resume cheap and deterministic.
- **One job at a time per project.** Prevents outline/prose races at the storage boundary.
- **Local-first.** Sessions, artifacts, and exports live under `.temp/sessions/<id>/`. Only model
  requests leave the machine.

## 2. Technology and repository layout

- Python 3.12 in `.venv` (AgentScope 2.0.12 does not currently install cleanly on the machine's
  Python 3.14 because `cryptography` has no x86_64 macOS wheel for 49+).
- AgentScope 2.0.12 `Agent` + `DeepSeekChatModel` (`deepseek-v4-pro`).
- FastAPI + Uvicorn for the local HTTP/SSE service.
- Electron + React + TypeScript + Vite for the desktop shell.
- Node environment is project-local (`desktop/node_modules`), npm registry is npmmirror.

```
novel-writer/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app factory + CLI entrypoint
│   │   ├── config.py            # paths, key resolution, auth token
│   │   ├── api/                 # routes, SSE, request models
│   │   ├── core/
│   │   │   ├── schemas.py       # Pydantic domain objects
│   │   │   ├── store.py         # session filesystem store
│   │   │   ├── wiki.py          # llm-wiki projection + log
│   │   │   ├── stages.py        # gate rules and state transitions
│   │   │   ├── context.py       # compact prompt context builder
│   │   │   ├── agents.py        # AgentScope runtime + stage agents
│   │   │   ├── prompts.py       # Chinese system prompts
│   │   │   ├── validation.py    # outline/story consistency checks
│   │   │   ├── jobs.py          # async job registry + event bus
│   │   │   ├── service.py       # use cases (generate, approve, write)
│   │   │   └── export.py        # txt/pdf/epub renderers
│   │   └── tests/
│   ├── requirements.txt
│   └── pytest.ini
├── desktop/
│   ├── electron/main.js         # window, backend sidecar, secure IPC
│   ├── electron/preload.js
│   ├── src/                     # React renderer
│   ├── package.json
│   └── vite.config.ts
├── docs/
├── scripts/
├── .temp/                       # ignored: sessions + development scratch
└── .venv/                       # ignored
```

Runtime data is never committed. `.python/` (uv-managed interpreter) and `node_modules/` are ignored.

## 3. Persistence model

### 3.1 Session tree

```
.temp/sessions/<session_id>/
├── SCHEMA.md               # domain schema, conventions, tags
├── index.md                # catalog of wiki pages + artifacts
├── log.md                  # append-only action log
├── state.json              # canonical project state (no chapter prose)
├── jobs.json               # last job records; running jobs marked interrupted on boot
├── usage.jsonl             # per-call token ledger: input/output/cache/estimated
├── raw/
│   ├── brief-seed.md       # immutable first user idea
│   └── conversation/       # JSONL chat transcript (UI replay only)
├── artifacts/
│   ├── overview.json       # StoryOverview
│   ├── characters.json     # CharacterBundle
│   ├── outline.json        # OutlineBundle
│   └── guidance.json       # optional WritingGuidance (negative list + samples)
├── chapters/
│   ├── ch-001.json         # ChapterDraft: text, summary, continuity, versions
│   └── ch-001.proof.json   # ProofreadResult + issues
├── wiki/                   # human/LLM-readable projection; regenerated on save
│   ├── overview.md
│   ├── characters/<id>.md
│   ├── outline.md
│   ├── guidance.md         # only when optional guidance is non-empty
│   └── chapters/ch-001.md
├── exports/
│   └── <slug>.<txt|pdf|epub>
└── snapshots/              # optional pre-overwrite copies for manual edits
```

`state.json` is canonical for structure and status. Stage artifacts are canonical for their
content. Wiki pages are a derived, linked view: they are rewritten atomically on every save and
are used for human browsing and resume orientation, never edited directly by the UI. This avoids
two sources of truth while still satisfying the llm-wiki persistence pattern.

### 3.2 llm-wiki conventions

- `SCHEMA.md` defines domain, frontmatter, tag taxonomy (`stage`, `character`, `world`, `outline`,
  `chapter`, `export`), linking rules and page thresholds.
- `index.md` lists every wiki page with a one-line summary and every canonical artifact.
- `log.md` is append-only: generation, edit, approval, reopen, proofread, export, failure.
- Every wiki page has YAML frontmatter (`title`, `created`, `updated`, `type`, `tags`, `sources`).
- Every page links to at least two neighbors using `[[...]]` wikilinks.
- The wiki is regenerated atomically per artifact and validated by lint tests (index completeness,
  broken links, required frontmatter).

### 3.3 State machine

Stages: `ideas → overview → characters → outline → chapters → proofread → publish`.

Per-stage status: `locked | ready | generating | review | approved | failed`.

Rules:

- A stage can be generated only when all prior stages are `approved`.
- Generation produces a draft and moves to `review` (or `failed`).
- Approval requires validators to pass and all prerequisites to be approved.
- Reopening an earlier stage invalidates downstream approvals (but keeps drafts). The UI warns
  before doing this.
- `publish` requires every chapter `approved` (proofread accepted) and proofreading complete.
- The project `stage` pointer is the first non-approved stage.

## 4. Domain schemas (canonical)

All models are Pydantic v2 and versioned by `schema_version`.

- `ProjectSettings`: language, genre, audience, target_words, chapter_count, pov, tense,
  content_rating.
- `StoryBrief`: title, premise, genres, themes, setting, time_period, tone, pov, tense, audience,
  target_words, chapter_count, must_include, avoid, extra_notes.
- `WritingGuidance` (optional): `negative` (`words`, `phrases`, `styles`, `notes`) plus
  `reference_samples[]` (`id`, `scenario`, `text`, `notes`, `created_at`). Empty means the
  feature is off. `ProjectState` keeps only `guidance_revision`, `negative_count` and
  `reference_sample_count` so snapshots stay small.
- `StoryOverview`: title, logline, synopsis (markdown), narrative_structure (five-act or nested),
  writing_style (voice, syntax, dialogue, imagery, banned devices), themes, setting, central
  conflict, stakes, ending_direction.
- `Character`: id, name, role, age, pronouns, appearance, personality, background, want, need,
  wound, arc, voice, relationships[], secrets, notes.
- `CharacterBundle`: characters[], relationship_map[], cast_notes.
- `ChapterPlan`: number, title, act (1–5), summary, purpose, beats[], pov, setting, characters[],
  conflict, turn, target_words, plants[] (foreshadowing ids), payoffs[].
- `ForeshadowingItem`: id, label, planted_chapter, payoff_chapter, status, notes.
- `OutlineBundle`: acts[] (each with title/purpose/summary/chapter_numbers), chapters[],
  foreshadowing[], storylines[] (id/name/summary/chapter_numbers), total_target_words.
- `ChapterDraft`: number, title, text, summary, continuity_facts[], character_states[],
  planted[], paid_off[], word_count, status (`drafted | proofread | approved`), revision.
- `ProofreadIssue`: id, category (`continuity | logic | character | prose | pacing | style`),
  severity, location, description, suggestion.
- `ProofreadResult`: chapter_number, revised_text, issues[], change_summary, accepted, revision.
- `ProjectState`: id, title, timestamps, stage, stages map, settings, brief, overview summary,
  chapter index, foreshadowing status, word counts, export records, chat summary, revision.

Validation beyond Pydantic:

- Outline: five acts non-empty; sequential unique chapters; every POV/character name exists; every
  plant has a valid payoff at or after the plant chapter; every storyline has ≥2 chapters; act
  target word sums match the project target within ±15%; chapter beats non-empty.
- Chapters: word count within 55–150% of target (configurable); no markdown headings/fences;
  chapter number contiguous; referenced foreshadowing ids exist.
- Proofread: revised chapter preserves paragraph count drift within a sane bound, no new
  characters/locations not in the bible without a flagged issue.
- Cross-stage: overview title and outline title agree; every named character in the outline exists
  in the cast; no duplicate names/ids.

## 5. Agent architecture

### 5.1 Runtime

One `Agent` is constructed per job, with a stage-specific system prompt and the minimum context
needed for that job. There is no long-lived AgentScope state. This is deliberate:

- resume is independent of process lifetime;
- context stays small (target 4k–20k tokens per call) despite a long novel;
- failed jobs cannot corrupt the next run.

`DeepSeekChatModel` configuration:

- model `deepseek-v4-pro`, context window 1,048,576, max output 65k (stage-specific lower caps);
- `thinking_enable=True`, `reasoning_effort="high"` (max for outline and consistency audit);
- temperature 0.85 for prose, 0.45 for structured planning, 0.2 for validation repair;
- retries 3, exponential delay; explicit timeout.

API key resolution (never persisted in the repo):

1. `NOVEL_WRITER_API_KEY` (for tests/CI);
2. `NOVEL_WRITER_API_KEY_FILE`;
3. `~/.deepseek-api-key.txt` (development convenience, matching the provided external key file);
4. otherwise a clear 503 with setup instructions.

Secrets are never logged, returned, or written to session files.

Each successful call reports the provider's `usage` payload (input, output and cached-input
tokens) to the service's usage recorder. The recorder appends one JSON line to `usage.jsonl`,
writes one structured `llm_call` line to the backend log, and publishes a `usage` event. The
summary is per book and includes per-stage totals, cache-hit rate and duration. When the provider
returns no usage (or in demo mode), counts are character-based estimates and are marked as such.

### 5.2 Stage agents and structured output

Each stage uses AgentScope `reply(..., structured_schema=...)` with a Pydantic model. The final
message carries `structured_output`, which is validated twice (Pydantic + domain validators).
One automatic repair call is allowed when validation fails; then the job fails with a readable
report.

- **Intake**: returns a conversational reply, 0–4 multiple-choice/open questions, a progressively
  updated `StoryBrief`, and `brief_complete`. Required fields gate completion. The user can also
  edit the brief form directly. Question cards collect answers locally; one explicit confirmation
  sends the whole batch as a single user turn, so the agent is not called once per option. Chat
  history for this stage is last 16 turns + a rolling summary; the brief is the compact state.
- **Overview**: brief + optional revision feedback → `StoryOverview`.
- **Characters**: brief + overview + feedback → `CharacterBundle`.
- **Outline**: brief + overview + cast + feedback → `OutlineBundle`; repair loop uses validator
  errors.
- **Chapter**: compact bible + plan + prior-chapter summary/tail + continuity ledger + feedback →
  `ChapterDraft`. It is forbidden to write beyond the chapter plan or to resolve future beats.
- **Consistency audit**: all chapter summaries + outline + foreshadowing matrix → global issues.
- **Proofread**: audit issues + chapter + style guide + adjacent summaries → `ProofreadResult`.
  Revisions preserve plot facts; new facts must be reported.

### 5.3 Context assembly

`ContextBuilder` is pure and unit-tested. It reads only approved/saved artifacts and emits a
budgeted structure:

- **Bible** (always): title, logline, genre, tone, POV/tense, style rules, themes, content limits.
- **Cast slice**: characters appearing in the chapter, plus protagonist/antagonist.
- **Outline slice**: current chapter plan, previous/next chapter one-liners.
- **Continuity slice**: chapter summaries up to N−1 (one line each), facts relevant by character/
  location keyword, open threads, foreshadowing due soon.
- **Previous prose tail**: last ~600 characters, not the full prior chapter.
- **Optional guidance**: when `guidance.json` is non-empty, the negative list is added to
  chapter/proofread prompts and mechanically checked after generation; up to two reference
  samples whose scenarios match the current chapter plan are added as craft references.
  Empty or unrelated guidance adds nothing to the prompt.
- **Hard budgets**: 30k chars for planning, 24k chars for chapters, 20k for proofread. Overflow
  drops low-priority continuity facts first and records a warning in the job.

Chat on resume uses: stage summary + last 10 UI messages + current artifact excerpt (max 4k
chars), never the whole manuscript.

## 6. Job and event system

Long model calls run as asyncio jobs, one per project.

`POST` generation endpoints return `202 {job_id}`. The frontend opens one SSE stream
(`GET /api/sessions/{id}/events`) and receives:

- `snapshot`: current state + active job + usage ledger + last 50 events (reconnect-safe);
- `job`: queued/running/succeeded/failed/cancelled;
- `delta`: text deltas for chat/streamed prose (never chain-of-thought);
- `artifact`: saved artifact kind + revision;
- `usage`: accumulated tokens for the book plus the call that just finished;
- `log`: human-readable progress (`正在校验章纲…`);
- `error`: actionable message.

Jobs persist to `jobs.json` on every state change. On backend startup, any `running/queued` job is
marked `interrupted` with a retry hint. Artifacts are written atomically (temp file + rename), so
an interrupted job never leaves a partial JSON artifact.

Cancellation is cooperative: the job task is cancelled, the model stream closes, and state is
left at the last committed revision.

## 7. HTTP API

All routes under `/api`, authenticated with a per-launch bearer token except `/health`. Electron
generates the token, passes it to the backend via environment and to the renderer via preload.
CORS is limited to the Vite dev origin.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | liveness, version, model id |
| GET | `/config` | key status (not key), model, data dir |
| GET | `/sessions` | list projects |
| POST | `/sessions` | create from seed idea |
| GET | `/sessions/{id}` | full state |
| DELETE | `/sessions/{id}` | delete project (explicit confirm) |
| GET | `/sessions/{id}/messages` | chat replay |
| GET | `/sessions/{id}/events` | SSE stream |
| POST | `/sessions/{id}/intake` | send chat message, returns job |
| PUT | `/sessions/{id}/brief` | save edited brief |
| POST | `/sessions/{id}/stages/{stage}/generate` | generate draft |
| POST | `/sessions/{id}/stages/{stage}/approve` | approval gate |
| POST | `/sessions/{id}/stages/{stage}/reopen` | reopen with downstream invalidation |
| PUT | `/sessions/{id}/overview` | save overview edits |
| PUT | `/sessions/{id}/characters` | save cast edits |
| PUT | `/sessions/{id}/outline` | save outline edits |
| GET | `/sessions/{id}/guidance` | read optional negative list + reference samples |
| PUT | `/sessions/{id}/guidance` | save optional guidance (not stage-gated) |
| POST | `/sessions/{id}/chapters` | generate next/selected chapter |
| PUT | `/sessions/{id}/chapters/{n}` | save prose edits |
| POST | `/sessions/{id}/chapters/{n}/proofread` | proofread one chapter |
| POST | `/sessions/{id}/chapters/{n}/accept-proof` | accept revised chapter |
| POST | `/sessions/{id}/proofread/audit` | global consistency audit |
| POST | `/sessions/{id}/exports` | render selected format |
| GET | `/sessions/{id}/exports/{fmt}` | download |
| GET | `/sessions/{id}/jobs` | active/recent job records |
| GET | `/sessions/{id}/usage` | accumulated token ledger + recent calls |

Errors use `{code, message, detail, retryable}` with stable codes (`STAGE_LOCKED`,
`VALIDATION_FAILED`, `MODEL_UNAVAILABLE`, `JOB_RUNNING`, …).

## 8. Export design

- **TXT**: UTF-8, title/author, one blank line between scenes, two between chapters, no markdown.
- **PDF**: ReportLab Platypus, A5-ish book block, serif CJK CID font (`STSong-Light`) for Chinese
  and Helvetica/Times for English; title page, running headers, page numbers; chapters start on a
  new page. Validate with pypdf page count and text extraction smoke.
- **EPUB 3**: generated with `zipfile` and XML escaping; `mimetype` first/uncompressed, container,
  package OPF, nav, chapter XHTML, CSS; metadata title/language/author/identifier; validate ZIP
  order, XML well-formedness, spine/nav consistency.
- Filenames sanitized; collisions get a revision suffix. Exports are recorded in state and log.

## 9. Desktop UI

### 9.1 Visual direction

"Modern manuscript desk": warm rice-paper ground, ink-black type, cinnabar seal accent, pine-green
secondary, fine rules, paper grain, restrained motion. Chinese serif for reading and display;
clean sans for controls. No purple gradients, no generic dashboard chrome.

Brand: **砚边 · Novel Writer** — the edge of the inkstone.

- **Library (书桌)**: project cards as book covers/spines, last stage, word count, resume.
- **Workspace**: three columns — stage rail (left), manuscript canvas (center), agent marginalia
  chat (right, collapsible). A thin top bar holds title, word count, save state, export.
- **Stage views**:
  - ideas: brief form + question cards + chat;
  - overview: synopsis editor + structure/style cards;
  - characters: character card grid + relationship map (CSS/SVG) + edit drawers;
  - outline: five-act accordion with chapter rows, storylines lanes, foreshadowing matrix;
  - chapters: TOC + prose editor + generation controls + word count;
  - proofread: issue list, before/after diff, accept/reject;
  - publish: format cards, export history, download/reveal.
- **Approval footer**: “保存修改 / 重新生成 / 确认并继续” with gate explanation.
- **Generation state**: inline progress with stage-specific verbs, elapsed time, cancel; never a
  blocking modal.
- **写作约束**: a title-bar button (also linked from the ideas stage) opens an optional dialog
  with three negative-list editors (words, phrases, styles) and scenario reference samples.
  Samples are selected per chapter by matching their scenario against the chapter plan; banned
  words/phrases surface as chapter warnings and proofread issues.
- **Token 用量**: a live title-bar chip shows the running total for the current book. It opens a
  ledger with input/output/cache-hit composition, per-stage totals, cache-hit rate and the most
  recent calls. Demo-mode estimates are explicitly marked.
- **Empty/error/loading states** are designed, not afterthoughts.

Accessibility: keyboard navigation, visible focus rings, 4.5:1 text contrast, reduced-motion
support, 13px minimum control text (16px prose), no color-only status.

### 9.2 Electron security

- `contextIsolation: true`, `nodeIntegration: false`, sandboxed renderer, strict CSP.
- Preload exposes only `{apiBase, token, openExternal, saveDialog, platform}`.
- Backend binds `127.0.0.1` on a random free port and requires the launch token.
- External links open in the OS browser; no arbitrary navigation.
- The Python sidecar is spawned by the main process from `.venv`; logs go to
  `.temp/logs/backend.log`. On quit, the child is terminated.

## 10. Testing strategy

- **Unit**: schemas, state transitions, store atomicity, wiki lint, validators, context budgets,
  key resolution, export structures (pdf pages, epub XML, txt encoding).
- **Integration**: FastAPI with a deterministic `FakeLLM` runtime; full happy path and failure
  paths (locked stage, concurrent job, invalid outline, interrupted job, resume).
- **Frontend unit**: API client, stage reducer, editor serialization (Vitest).
- **Blackbox E2E**: launch backend in fake-LLM mode + Vite preview, drive the full UI with
  Playwright (create project → brief → overview → cast → outline → chapter → proofread → export).
- **Real-API smoke**: opt-in `pytest -m real` / `scripts/smoke_real.py`, one structured call and
  one prose call; validates key/model/stream wiring without writing a full novel.
- **Acceptance**: a short Chinese novel (e.g. 6 chapters, ~8–12k characters) generated with the
  real model, proofread, exported to all three formats, then inspected for structure, continuity,
  encoding and page rendering. Screenshots captured for the UI.

Every phase follows: design note → implementation → unit/integration tests → code review →
commit → blackbox check → acceptance note.

## 11. Delivery phases

See `docs/PHASES.md`. The confirmed sequencing is a vertical slice first: all seven stages
reachable end-to-end with TXT export and resume, then PDF/EPUB, UI polish, and hardening.

## 12. Risks and mitigations

| Risk | Mitigation |
|------|------------|
| Model returns invalid JSON / violates outline | Pydantic + domain validators + one repair pass + explicit failure |
| Long generation blocks the UI | async jobs + SSE progress + cancel + persisted job state |
| Context grows with novel length | fresh agent per job, compact bible/ledger, prose tails, hard char budgets |
| Resume duplicates or loses work | canonical artifacts + atomic writes + append-only log + state revision checks |
| Chinese PDF garbled | CID font; render smoke test with extraction and page count |
| API key leakage | external resolution, SecretStr, redaction, never logged or persisted |
| Electron/Python lifecycle drift | main process owns sidecar, health handshake, token, graceful shutdown |
| No API key during grading | fake-LLM mode supports full blackbox flow; real smoke skips cleanly |
