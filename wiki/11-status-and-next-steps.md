# 11 · Status and Next Steps

## Current state (as of version 3.3.2, 2027-01-02)

- **3.3.2, 2027-01-02 - files another program is holding.** A state file held by antivirus or
  backup software no longer costs plans or decisions, opens the approval gate, or applies one
  click twice (D35-D37). Pushed to `develop`; package built (source only). 1078 unit tests + 8
  smoke. **No prompt repaste:** `agents.md` is unchanged. Field question: how often
  `internal_error` in the audit log names `StoreReadError` or `StoreWriteError`, and whether
  `decision_put_back` ever appears.

- **3.3.1, 2026-12-11 - math in plan text; taking a decided card off the page.** The
  approval and run cards draw the LaTeX a model writes in a goal or a task with bundled
  KaTeX (MathML, `vendor/katex/`, ground rule 1b), repairing the backslashes JSON eats; a
  decided card can be taken off the page with [목록에서 지우기]. Committed on `develop`; not
  pushed; the package was not rebuilt. 1049 unit tests + 8 smoke. **No prompt repaste:**
  nothing the model reads changed. Field questions: which browser the corporate PC has
  (MathML needs Chromium 109+); how often a formula falls back to source (it does not
  parse, or uses a `\u...` command JSON rejects).

- **3.3.0, 2026-11-18 - the workflow diagram.** `ADVANCED_WORKFLOW_PLANNING=1`
  adds a Mermaid flowchart to the plan, drawn on the approval page with node comments and
  `수정 요청(워크플로우)`; the guard in `planning/workflow.py` keeps the model's Mermaid
  drawable. mermaid.js is bundled in `vendor/` - the one exception to Ground rule 1, and
  browser-only. Off by default, and off it is 3.2. Committed on `develop`; not pushed;
  the package was not rebuilt. 1035 unit tests + 8 smoke. **No prompt repaste:** `agents.md` is
  unchanged - the rule is in the tool description, which only a flag-on server sends.
  Field questions: does the model send `workflow` unprompted by the prompt (watch
  `workflow_drawn_by_server` with `reason: missing`); how often is it refused
  (`workflow_refused`) and for what codes; does it answer a workflow comment with a redraw
  or with a whole new task list (`workflow_replanned`); does `state/workflow_render_failed.jsonl`
  ever get a line (it should not - each one is a guard bug).

- **3.3.0 (built 2026-10-22) - the approval page rebuilt as files.** `planning/web/` holds the
  page as HTML, CSS and nine scripts; cards are `html` templates, buttons use `data-act`,
  every colour is named once with the dark scheme in one block. Nothing on screen changed
  (shown step by step - [07](07-testing.md#the-approval-page-planningweb)), except three
  fixes found by looking at the page: the "agent stopped waiting" chip no longer vanishes
  ([D32](09-defects-and-lessons.md#d32)); confirmed files on a completion report are no
  longer green on green ([D33](09-defects-and-lessons.md#d33)); no note about picking an
  option under a completion report. A real completion report - rework sent back, redone,
  approved - was clicked through against a running server. The four colours that had no
  dark variant (the line between cards, an edited criterion's label, the agent note's edge,
  the error line) have one now, at about their light-scheme contrast. 950 unit tests +
  7 smoke at the time. Committed on `develop` in steps; not pushed; the package was
  not rebuilt.
- **3.2.0 - a run whose agent stopped can be cancelled.** A run card's stop waits for the
  agent's next report, so an agent that failed mid-plan left its card on the page for good
  ([D31](09-defects-and-lessons.md#d31)). 계획 강제 취소 takes the card off at once and
  closes the plan on the next tool call from any session. Task rows now end on their state
  label whether the title wraps or not. Nothing the model reads changed: no prompt repaste.
  887 unit tests + 7 smoke, all passing. Committed on `develop`; not pushed; the package was
  not rebuilt. Mechanism:
  [06](06-human-in-the-loop.md#cancelling-a-run-whose-agent-stopped-320).
- **3.1.0 - the gate on the transition, and the run in between.** For a mid-sized model that
  already thinks and remembers, on a host with no approval step. The server asks the human
  itself - the final `plan_and_think` call and the last `DONE` are the approval requests -
  so `request_user_approval` is only the call that keeps waiting. The approval page shows a
  running plan and takes a stop or a note, applied when the agent next reports a task.
  Changelog: [08](08-changelog.md); mechanism:
  [06](06-human-in-the-loop.md#the-gate-on-the-transition-310).
- **Tests:** 873 unit + 7 smoke, all passing (`tests/test_gate_and_run.py`,
  `tests/smoke_gate_and_run.py` are new; one unit test skips where symlinks cannot be
  created). `verify_install.py` runs the new smoke test.
- **Committed on `develop` (prompt, code, docs); not pushed.** The source-only package was built and
  verified (`verify_install.py`: GO, 50 manifest files, 873 unit + 6 of the 7 smoke tests);
  the `--with-python` variant was not rebuilt.
- **Repaste the prompt when deploying.** `agents.md` lost two rules (8 → 6). An agent on the
  3.0 prompt still works - its `request_user_approval(ASK_USER)` joins the request the
  server already opened - but it spends two calls per request that are no longer needed.
- **Nothing to configure.** Both settings default on. `PLANNING_MCP_AUTO_ASK=false` is the
  flow of 3.0, texts included; `PLANNING_MCP_RUN_CONTROL=false` hides the run card.

### 3.1.0 follow-up (field)

None of this could be measured here.
1. **Does the model still call `request_user_approval` after planning?** Harmless, but it is
   the call 3.1 removed: `approval_requested` lines without `by_server` on a 3.1 server are
   the model asking on its own. If a model does it every time, its prompt was not repasted.
2. **Does it re-send the plan or the DONE after `APPROVAL_PENDING`?** `call_held_for_human`
   right after a `by_server` request is that. The response says what was recorded
   ("Your plan is recorded ..."); if the model re-sends anyway, the wording needs work.
3. **Are stop and note used, and do they arrive in time?** `run_paused` and
   `run_note_applied` against `run_control_moot` (the request met the last task or a
   failure). Many moot requests mean tasks are too long for "applied at the next report" -
   the case for the execution gateway below.
4. **Does the model answer a note with `task_updates`?** `tasks_steered` against
   `steer_replanned` (it replaced the whole list) and `REVISION_INCOMPLETE` after
   `run_note_applied` (it rewrote a finished task or nothing).
5. **The shorter tool text and prompt** - the same question as 3.0's trim, one step further.

### 3.0.0 (previous)

- **3.0.0 - the verification contract and local repair.** Per task, `done_when` says what exists
  or is true when it is finished; the human approves it with the plan and may write it on the
  approval page and approve in the same click. A `result_log` that only repeats it is refused;
  inside `PLANNING_MCP_ARTIFACT_ROOTS` a file the task says it produced is looked for, and a
  missing one refuses the `DONE`. The completion page shows criterion, evidence and what the
  server found. A `FAILED` task is repaired in place with `task_updates`; finished tasks keep
  their results. Plan, research and decisions:
  [`docs/plan-3.0-verification-contract.md`](../docs/plan-3.0-verification-contract.md).
- **Tests:** 740 unit + 6 smoke, all passing (`tests/test_verification.py`,
  `tests/test_local_repair.py`, `tests/test_plan_eviction.py`, `tests/test_packaging.py` are new; one unit test skips where symlinks cannot be created).
- **Committed on `develop` (code, prompt, docs); not pushed.** Package with
  `.\package_source.ps1` (or `python tools/make_package.py`); it regenerates `MANIFEST.txt`,
  which is not tracked. The package now ships `agents.md` - the README points at it since
  3.0.0, and a package without it sent the operator to a file that was not there.
- **Repaste the prompt when deploying.** `agents.md` was rewritten for 3.0: shorter (31 lines,
  down from 46), with a line each for `done_when` and `files`. An agent on the 2.0 prompt
  will never send those fields, and carries rules the tool descriptions now say on their own.
- **File checks are off until configured.** Set `PLANNING_MCP_ARTIFACT_ROOTS` to the folder(s)
  the agent's tools write into (`;`-separated) or the server looks at nothing.

### 3.0.0 follow-up (field)

None of this could be measured here; the audit log is built to answer it.
1. **The repeat threshold** (`PLANNING_MCP_EVIDENCE_NOVELTY`, 0.3) was set from 20 hand-written
   pairs. `task_done.novelty` records every score and `done_repeats_criterion` every refusal:
   if real reports cluster just above 0.3, or honest ones are refused, move it.
2. **Does the model write criteria worth having?** `plan_finalized.criteria` lists the tasks
   that got one; `criteria_applied` records every time the human replaced or added one. Humans
   rewriting most of them means the description of `done_when` needs work, not the server.
3. **Does it repair or re-plan?** `task_repaired` against `repair_ignored`.
4. **File checks**: `file_not_found` followed by `file_claim_withdrawn` on the same task is a
   model that names files it does not write; `outside` checks mean the roots do not cover where
   the tools actually save.
5. **The trimmed tool text.** The new fields would have cost +336 estimated tokens, so the
   tool descriptions were cut to say each rule once: 3,903 (2.0.0) → 3,486 with every 3.0
   feature on. Nothing but repetition was removed, but a weak model may have been leaning on
   the repetition. Compare tool-call errors before and after: the `execution_blocked`,
   `done_without_start`, `done_out_of_order` and `done_without_evidence` rates in the audit
   log for the first sessions on 3.0 against the same model on the old text. (A client-side
   `-32602` never reaches the server, so it has to be read off the chat.) If they rise,
   restore the longer `UPDATE_TASK_PROGRESS_DESCRIPTION` first - it lost the most.
6. **The trimmed prompt.** Same question for `agents.md` (3,862 → 2,275 characters). The
   rules that left it are listed, with where each is now said, in
   `docs/phase3-anythingllm-agent-prompt.md`. Watch the three that used to be spelled out
   and now rest on the hint alone: after `LOOP_HALTED` the model must not retry
   (`loop_halted` followed by the same call again), a reworked task must not be re-planned
   (`plan_and_think_redirected` during a rework), and a failed task should be repaired, not
   re-planned (`repair_ignored`). If one regresses, put that one line back.

### 2.0.0 (previous)

- **2.0.0 - per-task alternatives**: the model proposes (`task_list` = recommendation,
  `alternatives`, `recommended_reasons`), the human picks on the approval page (radios, 권장,
  기타 → revision), the pick becomes the task, and the model never sees the unchosen options
  again. Also on the halt card and in the draft; chat-mode relay; off switch and limits.
  Plan and decisions: [`docs/plan-2.0-task-alternatives.md`](../docs/plan-2.0-task-alternatives.md).
- **Tests (then):** 528 unit + 6 smoke (`tests/test_alternatives.py`).

### 1.16.0 (previous)

- **1.16.0 - planning loops converge** ([D25](09-defects-and-lessons.md#d25),
  [D26](09-defects-and-lessons.md#d26)): thinking budget + draft submission, a finalized plan is
  not reopened by the model, calls wait on an open request, no second lap after completion, the
  circuit breaker with a halt card on the approval page, a `reasoning` model profile, per-mode
  tool descriptions, a rewritten conflict-free prompt (agents.md == README == Phase 3 Variant A),
  field telemetry + `tools/loop_report.py`, `max_active_plans` default 20. Host-side guide for
  thinking models: `docs/thinking-model-hosts.md`. Committed on `develop` in three commits
  (prompt, code, docs); not packaged or pushed yet - `MANIFEST.txt` is still the 1.15.1 one, so
  `verify_install.py` reports NO-GO on integrity until `make_package.py` is rerun.
- **Tests (then):** 443 unit + 6 smoke (`tests/test_loop_convergence.py`).

### 2.0.0 follow-up (field)

1. Watch how often models offer choices, and on which tasks: `plan_finalized` audit lines carry
   `choice_points`, `choices_applied` records what the human picked. If a weak model offers
   choices for facts it could check, lower `PLANNING_MCP_MAX_CHOICE_POINTS` or set
   `PLANNING_MCP_ALTERNATIVES=off` for that deployment.
2. If humans mostly keep the recommendation, the choice UI is costing attention for little; if
   they often pick 기타, the alternatives are not the right ones - both are visible in
   `choices_applied` and `revision_requested`.

### 1.16.0 follow-up (field)

The loop could not be reproduced here, so whether 1.16 fixes it is a field question:
1. Deploy with `PLANNING_MCP_MODEL_PROFILE=reasoning` for the thinking model, paste the new
   prompt, and apply the host settings in `docs/thinking-model-hosts.md` (sampling at the model
   card's values - **not** the README's ≤ 0.3, which is for non-thinking models - and a max-token
   cap).
2. After a few sessions run `python tools/loop_report.py`. Few calls with long `gap_sec` = the
   loop is still inside the thinking block (host settings); halts / auto-submits = across calls,
   now bounded by the server. Tune the `PLANNING_MCP_BREAKER_*` defaults from what it shows.
3. Breaker defaults (12 / 3 / 4 / 3) were set without field data and are deliberately
   conservative; a false trip costs one click on the halt card.

## Earlier state notes (1.13.2, kept for the packaging history)

- **Code:** feature-complete for the design. All four tools, blocking approval, multi-plan,
  shared approval surface, cross-process locking, failure-path hardening, leniency fuzzing,
  per-task plan review (1.10.0), auto-advance (1.11.0), goal revision (1.12.0), an explicit
  next-step message on every DONE including the last (1.12.1), and rework — a completion
  report can be sent back task by task without re-planning or losing evidence (1.13.0).
- **Tests (then):** 282 unit + 5 smoke, all passing. `verify_install.py` runs everything.
  Note: `TestApprovalPageSurface` / `TestPerTaskPageSurface` / `TestBlockingApproval` bind
  hardcoded ports 8788-8799. On a machine where something else already holds them, those
  tests fail on `srv.start()` returning False — a test-isolation weakness, not a server
  bug. Worth switching to ephemeral ports; the 1.13.0 page changes are covered
  socket-free by `TestCompletionPageTemplate` for exactly this reason.
- **Git:** on `develop`. Remote is `github.com/HaJaehee/PlanningHarnessMCP`.
  **NOT pushed.** Pushing is a user decision — the repo may be public and `docs/` contains
  deployment/security material; confirm before pushing.
- **Build artifacts (1.12.0, built 2026-07-28) — 1.12.1 and 1.13.0 have not been packaged yet:**

  | archive | size | sha256 |
  |---|---|---|
  | `dist/planning-mcp-1.12.0-20260728.zip` | 184,383 B | `8f976bc0618327bde7fa24e27ace231a62fcbd2bf92bbf617bb2213e4692f120` |
  | `dist/planning-mcp-1.12.0-20260728-with-python.zip` | 13,160,512 B | `db3f87fe3469673cfab1636ef2d0166178b23a44ccd8e62a9c6533df58942845` |

  Both were built from commit `74572a3`. The source-only archive was extracted to a scratch
  directory and `verify_install.py` returned **GO** there: 31 manifest files match, all modules
  import, 237 unit + 5 smoke tests pass. The `--with-python` variant is current again (1.11.0
  never had one).

  Every archive embeds its own `MANIFEST.txt`, which carries a build timestamp — so **the zip
  hash changes on every rebuild even when no source changed.** Re-record after building, and
  hand the hash to the corporate side out-of-band.
- **Live install:** `D:\planning-mcp` is **still on 1.11.0** — 1.12.0 has not been synced there.
  The 1.11.0 sync (2026-07-28) verified **GO** with its bundled runtime: 31 manifest files match,
  228 unit + 5 smoke tests pass. `state/` and `runtime/` were not touched by that sync; the
  previous code is at `D:\planning-mcp.backup-1.10.0-20260728-110855`.

  **The running processes stay on the old code until AnythingLLM restarts them** — Python reads a
  module once at import, so overwriting the files changes nothing already in memory. After
  syncing to 1.12.0, restart AnythingLLM and **repaste the agent prompt**: an agent still running
  the 1.11.0 prompt never sends `revised_goal`, so a user correcting the goal still leaves the
  old goal in the metadata — the server-side fix alone does not produce the behaviour.

  The same applies to 1.13.0, and more sharply: the server will reopen a single task and say
  so, but an agent running a pre-1.13.0 prompt has no rule saying "a rework is not a
  re-plan", and Phase 3c is what supplies it. **Repaste the prompt or the fix is half
  delivered.**

## Known open items

1. **~~`make_package --with-python` clobbers the repo's `MANIFEST.txt`.~~ Resolved in 3.0.0:**
   the repository's manifest and the archive's are now written separately
   (`manifest_text`), and only the archive's names the bundled runtime. Either variant can
   be built in any order and `verify_install.py` still passes in the repo. Original note: It appends a
   `runtime/python-3.x-embed-amd64.zip` line, which is correct *inside that archive* but names a
   path the repo working tree does not have — so a later `verify_install.py` in the repo reports
   `[FAIL] missing: runtime/...`. Workaround: build the `--with-python` variant **first** and the
   source-only variant **last**, so the repo is left with a manifest that matches it. A real fix
   would write the archive manifest without touching the repo copy.
2. **Push decision** — see above.
3. **~~AnythingLLM progressToken behaviour is unconfirmed.~~ Resolved in 1.14.0 — by removing
   the dependency rather than by answering the question.** The old note said the mitigation was
   "a client that supplies a progressToken, not a server change". That was wrong on both halves:
   `resetTimeoutOnProgress` defaulted to *false* in older TypeScript SDKs and is the client's
   option to pass regardless, so a token guarantees nothing and no server can check. The wait is
   now chunked into 45 s slices that no client kills. Whether AnythingLLM sends a token is now
   merely an optimisation, and `audit.jsonl` answers it directly: a `client_cancelled_call`
   entry records the client's real limit the first time it gives up.
4. **The chunked loop's cost on a weak model is unmeasured in the field.** Each 45 s slice is
   one extra tool call, so a 5-minute deliberation costs ~7. The refusal path is safe — a model
   that goes off-script gets `ok:false` and cannot change any state (see D20) — but if the
   corporate LLM will not reliably re-call, set `PLANNING_MCP_APPROVAL_MODE=return` and the
   human sends one chat message after deciding instead.

## Where to look for the next bug

From [09](09-defects-and-lessons.md#where-the-next-bug-probably-is): thinner-covered seams are
`models.py` serialization boundaries, `config.py` env parsing, SSE session cleanup on abrupt
disconnect, and retention pruning under many active plans. The reliable method: write the test
that asserts the guarantee, watch it fail.

## Possible future work (not started, design notes only)

- **Structural edits under per-task review.** 1.10.0 deliberately excludes add/delete/reorder
  because they renumber `task_id` and break the ordering invariants in `can_start_task` /
  `unfinished_before`. Doing it properly means a stable task identity separate from the ordering
  key, which is a real change to `models.py` and every id the model holds. Only worth it if the
  field shows people reaching for 계획 전체 재작성 mainly to add one step.
- **Measure whether models actually use `task_updates`.** The audit log records
  `targeted_revision_ignored` every time a model answers a targeted request with a whole
  `task_list`. That count against `tasks_revised` is the metric; if it stays high for the
  corporate model, the fix is prompt/hint wording, not more server logic.

- **Stopping a tool that is already running.** 3.1's stop is applied when the agent next
  reports a task, because that is the first moment the server hears from it. A task that
  runs for minutes cannot be interrupted. Only the gateway below would change that.
- **Per-task notes on the run card, and structural edits.** The note is one text box for
  everything that is left; adding, deleting or reordering tasks still needs a whole
  `task_list` (see the first item).
- **Gate execution itself.** The gate governs our own tools; the model executes with other
  AnythingLLM skills we can't intercept. To close that, execution would have to become one of
  *our* tools (e.g. `execute_step` checking `plan_status == APPROVED`). Significant redesign;
  only worth it if disabling other skills during bring-up proves insufficient. Since 3.0 there
  is a second reason and a place to put the result: a server that fronted the other MCP servers
  (a gateway) would *see* each tool call, and could attach it to the running task as observed
  evidence in `Task.checks` - closing, for MCP tools, the gap file checks only narrow. Outlined
  in `docs/plan-3.0-verification-contract.md` §7; AnythingLLM's built-in skills would still
  bypass it.
- **Plan memory.** Offer a plan the human approved and certified as the starting point for a
  similar goal, and show "what you picked / wrote last time" from `choices_applied` and
  `criteria_applied`. Needs field evidence that requests repeat. `docs/plan-3.0-...` §6.
- **Retention/pruning polish** for the multi-plan era (ensure pruning never touches an active
  plan under `max_active_plans` pressure; there is a base test to extend). Since 3.0.0 the
  limit itself is handled - the least recently used unfinished plan is evicted - and the
  field question is the floor: `plan_evicted.idle_seconds` in the audit log shows how idle
  the victims really were. If they cluster just above 300 s, live plans are being caught and
  `PLANNING_MCP_EVICT_MIN_IDLE` should go up; a refusal at the limit (`PLAN_AMBIGUOUS` with
  20 plans) means every plan was in use, or the floor is too high for how the PC is used.

## Hard rules for whoever continues (repeat of README, because they matter)

1. Zero third-party dependencies. Standard library only.
2. Never crash a call — always the `ok/plan_status/next_action/next_action_hint` contract.
3. Never report a lost write as success.
4. The approval gate is enforced, not requested; blocking approval physically pauses the loop.
5. Approval binds to the exact plan version the human saw (fingerprint).
6. Tool schemas are generated from the enums in `models.py` — keep them in sync there.
7. **Before trusting a seam, write the test that fuzzes it.** This is how every real bug here
   was found.

## Fast orientation for a fresh AI session

1. Read [README.md](README.md) and this page.
2. Skim [09-defects-and-lessons.md](09-defects-and-lessons.md) — it's the fastest way to
   understand what's fragile and why the code looks the way it does.
3. `python -m unittest discover -s tests` to confirm a green baseline (~13 s).
4. For any change touching concurrency/approval, run the relevant smoke test too.
