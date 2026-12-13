# Acceptance Report

Date: 2026-11-22 (Asia/Shanghai)
Host: macOS 12.7.6, Intel x86_64; Python 3.12.13; Node 24; Electron 30.5.1.
Model: `deepseek-v4-pro` via the official DeepSeek endpoint. The key was loaded from the
external file `~/.deepseek-api-key.txt`; no credential is present in the repository.

## 1. Automated gates

| Gate | Command | Result |
|------|---------|--------|
| Backend unit + integration | `.venv/bin/pytest` | **40 passed** |
| Renderer type check + build | `npm run build` | **passed** |
| Renderer unit | `npm test` | **10 passed** |
| Electron blackbox | `npm run blackbox` | **passed** |
| Fake full pipeline | brief → overview → cast → five-act outline → 6 chapters → audit → proofread → EPUB save | **passed** |
| PDF structure | pypdf page count + CJK extraction | **passed** |
| EPUB structure | mimetype first/uncompressed, XML parse, OPF/nav/spine | **passed** |
| Wiki lint | 0 broken links, 0 missing frontmatter, index complete | **passed** |
| Credential scan | no key material in tracked files | **passed** |

The independent review and every accepted finding are recorded in `docs/REVIEW.md`.

## 2. Electron blackbox

`npm run blackbox` launches the real Electron shell with the deterministic fake model and
drives the same UI a user sees:

1. Create a project and complete intake.
2. Approve the brief; generate and approve overview, cast and five-act outline.
3. Generate all six chapters.
4. Run the whole-book audit; proofread and accept every chapter.
5. Approve proofreading.
6. Export EPUB; the test intercepts the native save dialog and verifies the file on disk.
7. Return to the library and verify the completed project card.

Screenshots are under `.temp/blackbox/screens/`. Committed review images:
`docs/screenshots/library.jpg`, `characters.jpg`, `proofread.jpg`, `publish.jpg`.

## 3. Real-model acceptance novel: 《灯熄之前》

A five-chapter Chinese literary-suspense novella, planned and written through the real
`deepseek-v4-pro` API. It exercises intake, structured overview/cast/outline, sequential
chapter generation with continuity context, the consistency audit, per-chapter line editing,
acceptance, all three exports, and explicit publish confirmation.

| Item | Result |
|------|--------|
| Project/session | `s-20261122-103849-becd3e` (under `.temp/_dev/real-accept-sessions/`) |
| Brief | 5 chapters, 8,000-character target, third-person limited, adult readers |
| Intake | 17 s |
| Overview | 166 s |
| Cast | 184 s |
| Outline | 156 s (5 chapters, 5 acts, 6 clues, 4 storylines) |
| Chapter generation | 75 / 135 / 120 / 134 / 117 s |
| Whole-book audit | 279 s, 6 findings (one high timeline tension, two medium, two low, one word-count note) |
| Proofread | 394 s and 133 s with model thinking; chapters 3–5 after the non-thinking line-edit path: 17 / 15 / 15 s (chapter 3 had one timeout before retry) |
| Final word count | **6,548** Chinese characters (82% of the 8,000 target; all chapters passed the hard range) |
| Final stage | **publish / approved** |
| TXT | `灯熄之前.txt`, 24,444 bytes |
| PDF | `灯熄之前.pdf`, 38,077 bytes, 20 pages, CJK text extractable |
| EPUB | `灯熄之前.epub`, 17,617 bytes, valid ZIP/XML, `mimetype` first and uncompressed |
| Wiki lint | **0 issues** |

Real-session UI: `docs/screenshots/real-library.jpg`, `real-workspace.jpg`, `real-proofread.jpg`.

### Narrative quality notes

- The story closes: the future letter, the mother's unsent letters, the lighthouse extinction,
  and the daughter's decision to stay and deliver the dead letters all pay off.
- The audit's strongest finding is a cross-chapter time-span tension: the premise promises
  “three months until the lighthouse goes dark”, while several middle chapters compress the
  action into days. The line editor fixed local contradictions and explicitly declined to
  rewrite the global date choice without the author; this is visible in the proofread issues
  and is the main known editorial limitation of this acceptance run.
- The proofreader also caught and fixed local continuity issues (e.g. a key action order,
  a number inconsistency, repeated narration) and preserved the authored voice.
- 6,548 characters is a novella, not a full-length novel. It is sufficient to validate the
  pipeline and all gates; a full-length project is a matter of choosing a larger target and
  continuing the same loop.

## 4. Manual UI acceptance

- Chinese UI at 1440×930; all seven stages reachable; no uncaught page errors in the blackbox.
- Review gates, dependency-stale errors, reopen, dirty guards and failed-job recovery behave as designed.
- Missing-key banner appears without a key; demo mode is labeled.
- Resume after app restart reopens the last project from disk; a 40-chapter context fixture stays
  under the 24k-character chapter budget.
- Native save is constrained to the project `exports/` directory; publish completes only after
  the save succeeds.

## 5. Known limitations accepted

- One job per project; a process crash marks the job interrupted and preserves the last committed artifact.
- PDF uses ReportLab's built-in `STSong-Light` CID font; it renders CJK correctly on this host
  but is not embedded.
- App Store packaging/notarization is out of scope; `npm run dev` / `npm start` is the supported
  desktop run path.
- Wiki pages are a projection; edits are made through the UI and canonical JSON.

## 6. Optional writing guidance checks (2026-12-13)

- Backend: guidance schema/store/API roundtrip, empty-is-inert behavior, prompt injection,
  reference-sample matching, banned word/phrase detection, proofread and audit findings.
- Renderer: guidance dialog edits a negative word and a scene sample, saves the full payload,
  and closes on success.
- Electron blackbox: opens the guidance dialog, adds a banned phrase and a scene sample through
  the real UI, saves, and confirms the title-bar count before continuing the full pipeline.
