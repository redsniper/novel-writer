# Delivery Phases

Each phase is a vertical, reviewable increment. The cycle is mandatory:

1. Design note (this file + `docs/DESIGN.md` sections)
2. Implementation
3. Unit + integration tests
4. Code review (self-review plus independent subagent review for phases 2, 5, 6, 8),
   including the confidential-content check in `docs/REVIEW.md`
5. Commit
6. Blackbox check
7. Acceptance note in `docs/ACCEPTANCE.md`

## Phase 0 — Foundation and design ✅

- [x] Product choices confirmed: Chinese UI + Chinese default output, guided stage workspace with
  chat, vertical slice first.
- [x] Architecture, data model, API, UI direction, testing strategy documented.
- [x] Repository scaffold, requirements lock, config/key resolution, app factory, health route.
- [x] Electron shell with secure preload and Python sidecar lifecycle.
- [x] Baseline tests and `npm run dev` launcher.
- **Exit**: `pytest` green, backend health reachable, Electron blank workspace opens, commit.

## Phase 1 — Session store, wiki persistence, state machine ✅ ✅

- Session creation/listing/loading/deletion under `.temp/sessions/<id>`.
- Atomic JSON/markdown writes; SCHEMA/index/log generation; wiki lint.
- Stage gates, invalidation on reopen, project summary.
- Tests: store round-trip, atomic failure, wiki lint, transitions, resume listing.
- **Exit**: create/load/resume state is durable and tested; commit.

## Phase 2 — Agent runtime, ideas, overview (vertical slice starts) ✅ ✅

- DeepSeek model factory, key resolution, prompt library.
- Deterministic fake runtime for tests.
- Job manager + SSE events + cancellation.
- Intake chat (questions + progressive brief), brief save/approve.
- Overview generation, edit, approval; repair pass.
- Tests: fake full slice, job lifecycle/reconnect, prompt context budget, real-API smoke.
- **Exit**: create project → gather brief → generate/approve overview using real model; commit.

## Phase 3 — Characters and outline ✅ ✅

- Character generation/edit; stable ids; cast validation.
- Outline generation with five acts, storylines, foreshadowing.
- Domain validators (structure, references, clue payoff, word targets) + repair loop.
- Tests: character validation, outline conflict cases, cross-stage consistency.
- **Exit**: brief + overview → cast → valid 5-act outline with clue matrix; commit.

## Phase 4 — Chapters and continuity ✅ ✅

- Chapter context builder (bible, cast slice, outline slice, continuity, prose tail).
- Sequential chapter generation, atomic save, word-count guard, continuity ledger.
- Chapter editing, regenerate with feedback.
- Tests: context budgets/selection, chapter validation, sequential consistency, resume mid-book.
- **Exit**: 3+ chapters generated in order with no unplanned spoilers, resumable; commit.

## Phase 5 — Proofreading and export ✅ ✅

- Consistency audit across chapters/outline/clues.
- Per-chapter proofread with issue list, diff-ready revisions, accept/reject.
- TXT/PDF/EPUB renderers, metadata, sanitized filenames, validation.
- Tests: audit parser, proofread acceptance, PDF text/page checks, EPUB XML/ZIP checks.
- **Exit**: full manuscript proofread → all three formats open and render; commit.

## Phase 6 — Electron UI vertical slice ✅ ✅

- Library, new-project flow, stage rail, brief form, editors, character cards, outline matrix,
  chapter TOC/editor, proofread diff, publish panel.
- Marginalia chat, generation progress, save/approve/regenerate controls, toasts/errors.
- Design system: rice-paper/ink/cinnabar; responsive 1100px+; reduced motion.
- Tests: Vitest for state/API; Playwright blackbox against fake-LLM backend.
- **Exit**: full loop driven through Electron UI; screenshots; commit.

## Phase 7 — Resume, context hardening, offline behavior ✅ ✅

- Resume orientation from wiki/state, context-size assertions, chat summarization.
- Interrupted job recovery, retry UX, offline/model-unavailable states.
- Session deletion confirmation; data directory reveal; settings/key status.
- Tests: simulate restart mid-job, large 40-chapter project fixture, truncated/corrupt artifact.
- **Exit**: kill app during generation, relaunch, resume without context bloat; commit.

## Phase 8 — Acceptance, packaging polish, docs ✅ 🟡 in progress

- Real-API acceptance novel (5 chapters) through all stages, proofread, three formats.
- Electron dev launcher; production renderer build; optional mac `.app` packaging spike.
- Independent code review and fixes.
- README, runbook, key setup, limitations, acceptance report, screenshots.
- **Exit**: blackbox acceptance passes, deliverables documented, final commit.

## Backlog (only if time and user approves)

- Character relationship graph interaction, drag-to-edit storylines.
- Cover generation, author metadata presets, DOCX export.
- Multi-model routing, per-stage model settings.
- Cloud sync, collaboration, version diff/merge UI.

## Delivery status (2026-11-22)

All phases are implemented and verified. The deterministic Electron blackbox passes
end-to-end; the independent review findings are fixed; the real five-chapter acceptance novel
《灯熄之前》 has been proofread, exported to TXT/PDF/EPUB, and confirmed as published. Packaging
beyond the local Electron launcher remains explicitly out of scope for this delivery.

## Delivery status (2026-11-22)

All phases are implemented and verified. The deterministic Electron blackbox passes
end-to-end; the independent review findings are fixed; the real five-chapter acceptance novel
《灯熄之前》 has been proofread, exported to TXT/PDF/EPUB, and confirmed as published. Packaging
beyond the local Electron launcher remains explicitly out of scope for this delivery.
