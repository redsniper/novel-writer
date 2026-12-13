# Independent Code Review and Resolution

An independent reviewer audited the backend, Electron shell and renderer after the first
vertical slice. The review was read-only; every accepted finding below was fixed and covered
by a test where practical.

## Review principles

Every self-review and independent review checks these principles before a commit is approved:

1. **No confidential content is checked in.** API keys, tokens, passwords, private keys,
   credentials, personal data, and local secret files must not appear in source, tests,
   fixtures, documentation, screenshots, commit messages, or git history. Real values belong in
   environment variables, an external key file, or ignored `.temp/` files. If a secret is found,
   remove it from the working tree and history, rotate the credential, and record the cleanup.
2. **Review gates stay explicit.** User confirmation, stage prerequisites and validation remain
   mandatory; no model output or UI shortcut may silently bypass them.
3. **Behavior changes are tested.** New or changed behavior needs unit/integration coverage, and
   the relevant local test, typecheck or blackbox gate must pass.
4. **Canonical data stays canonical.** JSON artifacts, `state.json` and the append-only log are
   the source of truth; wiki pages and UI projections are derived and must remain consistent.

| # | Severity | Finding | Resolution |
|---|----------|---------|------------|
| 1 | High | Reopening an upstream stage hid its artifact; regeneration was then refused because downstream artifacts existed, leaving no editor. | Artifact read endpoints now return `null` for “not generated” and the UI always loads existing artifacts, including `ready` stages after reopen. The editor remains available for manual repair. |
| 2 | High | Rewriting chapter N did not invalidate chapter N+1's summary/continuity. | Added `draft_revision` and `prev:<revision>` to chapter source signatures; approving chapters rejects any stale downstream chapter. Legacy outline-only signatures are migrated once, then enforced. |
| 3 | High | Proof acceptance marked the proof accepted before applying it to the chapter, so a crash could strand an accepted-but-unapplied revision. | Chapter is written first; proof is marked accepted second. Repeating acceptance is idempotent when the text is already applied. |
| 4 | Medium | “Publish” was marked complete even if the native save dialog was canceled; exports wrote directly over the previous good file. | Export now only moves publish to `review`; the UI approves publish after the save IPC succeeds. TXT/PDF/EPUB render to a temp file and `os.replace` atomically. |
| 5 | Medium | Two app instances could write the same session directory. | Electron takes `requestSingleInstanceLock()`; second launches focus the existing window. |
| 6 | Medium | SSE reconnect snapshot did not replay chat messages. | On snapshot the renderer re-reads the persisted transcript, so a reply produced while disconnected appears. |
| 7 | Medium | Manual prose edits left stale summary/continuity facts, and planned clue ids were treated as actually planted. | Edited chapters set `ledger_stale`; chapter context and audit digests exclude stale notes. Generated chapters must explicitly report planned plants/payoffs or the validation/repair loop fixes them. |
| 8 | Low | Launch token was visible in Electron process arguments. | Token is now fetched synchronously over a private IPC channel from preload; argv contains no credential. |

Additional hardening from the review: chapter approval re-validates prose length/format;
legacy chapter signatures migrate explicitly; proof files are deleted when the chapter is
regenerated or manually edited; SSE subscribes before taking its snapshot.

## Verification after fixes

- `.venv/bin/pytest` — 40 passed.
- `npm test` — 10 passed.
- `npm run build` — clean.
- `npm run blackbox` — full seven-stage Electron loop, proofread, EPUB save, library resume.
- Real five-chapter acceptance run on `deepseek-v4-pro` (see `docs/ACCEPTANCE.md`).

Residual risks are documented in the README: single-user local design, non-embedded PDF CJK
font, and no App Store packaging/notarization.
