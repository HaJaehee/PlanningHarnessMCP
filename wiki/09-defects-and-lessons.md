# 09 · Defects and Lessons

The 26 real defects found while hardening the server, each with root cause, symptom, and fix.
**This is the highest-value page for predicting where the next bug is.** Every one lived in a
place that had no test, and several were *silent* — the server reported success while losing
data or disarming the safety gate. D16 and D17 were found in *use* rather than by testing, and
both were the same shape: a state the protocol could reach but had no instruction for. D18 and
D19 came from *looking at the running system* — one by reading the page a human decides on,
one by scripting a model that ignores every hint. D20–D22 came from *reading the other side's
source and issue tracker*: an SDK default this code had documented backwards, and two guards
whose names asserted an invariant the code never checked. D25 was a field report that could
not be reproduced here at all (a corporate model, behind an air gap): it was located by scripting
the calls a looping model makes and watching which of them the server simply accepted, and D26
fell out of the same script.

The meta-lesson, stated once: **a green test suite over untested seams means nothing.** The way
these were found was to write a test asserting a *guarantee* (not the current output) for each
untested seam — threading, transports, locking, failure paths, hostile input — and watch it
fail.

---

<a id="d1"></a>
## D1 — Stale approval authorized later execution (1.4.0)
**Symptom:** approval popup never appeared, yet the agent executed. A `plan_state.json` from the
morning held a plan still marked `APPROVED`.
**Root cause:** `plan_and_think` redirected a *new, different* goal onto the old approved plan;
`request_user_approval(ASK_USER)` short-circuited with "already approved" so nothing blocked;
`update_task_progress` sailed through. A 5-hour-old approval licensed today's execution.
**Fix:** approval **expiry** (TTL, default 1800 s, unreadable timestamp = expired) checked at all
three entry points; a different goal no longer inherits an approval.

<a id="d2"></a>
## D2 — Approval window closed too early (1.5.0)
**Symptom:** approve/reject buttons vanished ~55 s after appearing, before the human answered.
**Root cause:** on tool-call timeout the server *cleared* the approval request.
**Fix:** leave the request published on timeout; collect a late click on the next tool call and
apply it (fingerprint-checked). The wait has a ceiling; the human does not.

<a id="d3"></a>
## D3 — Concurrent plan loss across processes (1.6.0)
**Symptom:** two near-simultaneous `plan_and_think` calls from different processes both got
`plan_20260724_0001`; one plan vanished from disk entirely (atomic write, so no corruption —
just a silent lost update).
**Root cause:** `Store.lock` is a `threading.Lock` — no effect across processes, and ghost
processes on one state dir are normal.
**Fix:** OS-level file lock (`state/.txnlock`) around the load-mutate-save cycle.

<a id="d4"></a>
## D4 — Per-process approval pages (1.7.0)
**Symptom:** approval requests raised by one process appeared on a port the human wasn't
watching, then timed out — the gate silently degraded to "asked, nothing stopped it".
**Root cause:** approval state lived in process memory; each process bound its own port.
**Fix:** shared `state/approval.json`; a singleton page elected by port binding with `/api/health`
peer detection and automatic takeover.

<a id="d5"></a>
## D5 — Transaction not mutually exclusive across threads (1.8.1)
**Symptom:** a test asserting mutual exclusion caught two threads inside the critical section at
once. Combined with D6's threaded transport, the D3 fix was *silently off* for same-process
concurrency.
**Root cause:** the nesting-depth counter was a shared instance attribute; a second thread saw
`depth != 0`, skipped the lock, and walked in.
**Fix:** per-thread depth and lock handle via `threading.local()`.
**Lesson:** re-entrant lock state must be thread-local, always.

<a id="d6"></a>
## D6 — Blocking approval stalled other sessions 52 s (1.6.0)
**Symptom:** an unrelated `get_current_plan` waited 52 s while another session's approval was
pending.
**Root cause (two):** (a) the store lock was held across the human wait; (b) the stdio read loop
handled requests inline, so nothing else was even *read*.
**Fix:** `store.paused()` releases the transaction during the wait (caller re-reads + re-verifies
after); the stdio loop handles each message on its own daemon thread (responses matched by id).

<a id="d7"></a>
## D7 — Single plan slot evicted concurrent sessions (1.8.0)
**Symptom:** two conversations working at once; the second's plan replaced the first's.
**Root cause:** a single `active_plan_id`.
**Fix:** plans coexist; route by explicit id / goal / only-active; `PLAN_AMBIGUOUS` + directory
when unclear; hints qualified with the plan_id. **Follow-on bug caught by the smoke test:** after
a blocking wait the handler resolved "the active plan" and picked up a *sibling*; fixed to re-read
by its own id.

<a id="d8"></a>
## D8 — File-lock timeout did nothing (1.8.1)
**Symptom:** a 0.3 s lock holder stalled the next caller ~10 s; the `timeout` argument was inert.
**Root cause:** Windows `msvcrt.locking(LK_LOCK)` blocks internally ~10 s before failing.
**Fix:** non-blocking attempts (`LK_NBLCK` / `LOCK_NB`) in a 50 ms retry loop honouring our own
timeout.

<a id="d9"></a>
## D9 — Permanent lock failure burned the whole timeout (1.8.1)
**Symptom:** the test suite took 33 s; a lock on a missing directory retried for 20 s.
**Root cause:** transient failure (peer holds file) and permanent failure (no such dir) were
treated the same.
**Fix:** a missing parent directory fails immediately; only genuine contention retries. Suite
33 s → 13 s.

<a id="d10"></a>
## D10 — SSE POST hung; no SSE heartbeat (1.8.1)
**Symptom:** under SSE, a blocking approval left the POST hanging until the client gave up;
approvals silently fell back to the 55 s no-token ceiling.
**Root cause:** `do_POST` ran `handle_message` *before* sending 202; and no notifier was wired
for SSE, so progress heartbeats were impossible.
**Fix:** send 202 first, run the work on a thread, deliver the result over the SSE stream; add
`_SseNotifier` that fans heartbeats to open streams.
**Lesson:** stdio was tested; SSE was not — so SSE was where the bug was.

<a id="d11"></a>
## D11 — Four "reported success on a failed write" defects (1.8.1)
Writing failure-path tests for `store`/`approval` failed **7 times immediately**; the common
shape was *"failed but answered success"*:
- **D11a** `Store.save` logged an `OSError` and returned → `ok:true` for a mutation never
  written; the model executes a plan the server has no record of. **Fix:** raise
  `StoreWriteError` → `INTERNAL_ERROR` + resync hint.
- **D11b** valid JSON of the wrong shape (e.g. `plans` a list) raised in `State.from_dict` on
  *every* call, wedging the server permanently on `INTERNAL_ERROR`. **Fix:** quarantine like any
  corrupt file, start empty.
- **D11c** `ApprovalStore.publish` / `record_decision` returned success when the write failed →
  a request nobody can answer; the gate silently disarmed. **Fix:** `_write` returns bool;
  `publish` returns `None` on failure → handler emits the loud `NOT hard-paused` warning.
- **D11d** a cancelled/completed/revised plan left a live-looking approval request on the page
  whose buttons did nothing (discarded on fingerprint). **Fix:** withdraw the plan's entry on
  every settling transition.
**Test lesson:** patch the *specific* store's `_write`, never `os.replace` globally — `os` is
shared, so a global patch breaks the other store and tests the wrong thing.

<a id="d12"></a>
## D12 — `normalize()` outside the guard; crashed on non-string keys (1.8.1)
**Symptom:** a crafted non-string key made `normalize` call `.lower()` on a non-str and raise —
and because `normalize` ran *before* dispatch's try block, it escaped as a raw JSON-RPC error
instead of the graceful `ok:false` a weak model needs.
**Fix:** move `normalize()` inside the exception guard (any future leniency bug now degrades
gracefully); drop non-string keys; reject NaN/inf for integer fields. Fuzzed against nested
objects, mixed types, nulls, 100k-char strings across all four tools — it must never raise.

---

<a id="d13"></a>
## D13 — Goal drift forked plans silently (1.8.2)
**Symptom:** during multi-step drafting, the model rephrasing its `goal` between steps created a
second (third, …) plan; at approval time the model hit `PLAN_AMBIGUOUS` with plans it didn't
know it had. A period-only difference ("find file" vs "find file.") also forked.
**Root cause:** routing was by exact goal string, and the model repeating the goal verbatim
every step is exactly the kind of discipline a weak model lacks.
**Fix:** use `step_number` as the start-vs-continue signal. `step==1` starts a new plan;
`step>1` with no goal match returns `GOAL_NOT_MATCHED` + the active-goal list so the model picks
the exact one (or sends `plan_id`), never forking. Goal matching ignores trailing punctuation.
**Lesson:** any routing key the *model* must reproduce is a key the model can forget — give it a
way to recover (a list to pick from) instead of guessing on its behalf.

<a id="d14"></a>
## D14 — Tasks planned but never executed; plan reported finished (1.9.0)
**Symptom (field report):** the small model drove one full plan-approve-update-recover cycle
correctly, then stopped doing the actual work: it marked tasks `DONE` in a row without
performing them and reported the plan complete.
**Root cause:** `DONE` was accepted unconditionally. Missing `IN_PROGRESS`, missing
`result_log`, and out-of-order completion were all *notes*, not refusals — and `all_done()`
awarded `COMPLETED` on the model's word alone. The server treated a **claim** as a **fact**.
**Fix, three layers:**
1. `DONE` is refused unless the task was started, all earlier tasks are finished, and
   `result_log` is real evidence (`TASK_NOT_STARTED` / `TASK_OUT_OF_ORDER` /
   `MISSING_RESULT_LOG`). Since `IN_PROGRESS` already enforces order, batch-marking becomes
   structurally impossible.
2. Evidence is judged by **content, not length** — an exact-match filter for bare success
   phrases ("완료", "done", "ok", repeating the task title) plus a low floor of 8 normalized
   characters. A first attempt used a 15-character minimum and wrongly rejected
   `"매출 표 12행을 추출함"`, a perfectly concrete Korean outcome; length is a bad proxy in a
   dense script.
3. `COMPLETED` is no longer reachable by the model: the last `DONE` moves the plan to
   `AWAITING_COMPLETION`, and a human must approve a per-task **completion report**. The
   fingerprint covers each task's status and `result_log`, so the evidence cannot be edited
   after the human saw it.
**Lesson:** the server cannot observe work, so anything the model *asserts* about work must
either carry evidence or be verified by a human. Accepting an unverifiable claim with a
warning note is the same as accepting it.

<a id="d15"></a>
## D15 — The goal could not be corrected (1.12.0)
**Symptom:** the user says "that is not what I meant — Q4, not Q3". The model re-plans and the
tasks change, but the plan's `goal` cannot: it is fixed at creation. The server then shows the
disowned goal on every response, in `get_current_plan`, and at the top of the approval page,
while executing tasks written for the corrected one.
**Root cause:** `goal` was doing two jobs — the routing key (D13) and the human-facing statement
of intent. Freezing it protected the first job and broke the second. The stated justification,
auditability, does not actually require immutability; it requires a *record*.
**Fix:** `revised_goal` on `plan_and_think` updates `goal` in place while `original_goal` and
`goal_history` keep the anchor and every hop (`goal_revised` audit event). Identity (`plan_id`,
tasks, evidence) is what stays fixed. Former goal texts keep routing to the plan so a model one
turn behind the correction does not lose it; punctuation-only changes are not recorded; and a
revision on an `APPROVED` plan is recorded with an explicit note that the human approved the
*previous* goal.
**Lesson:** "immutable for audit" is usually a record-keeping requirement wearing a constraint's
clothes. In a conversational system the user's intent is discovered, not declared — any field
holding that intent must be able to follow a correction, or the metadata starts describing a
plan that no longer exists.

<a id="d16"></a>
## D16 — The model stopped without reporting completion (1.12.1)
**Symptom:** observed in use. Every task gets done and marked `DONE` with real evidence, the
server moves the plan to `AWAITING_COMPLETION` and answers
`next_action = CALL_REQUEST_USER_APPROVAL` — and the model ignores it, writing a final answer to
the user instead. The completion report, the one gate that puts a human in front of the
evidence, is never requested. The plan stays `AWAITING_COMPLETION` forever; nothing is corrupted,
but the HITL check silently does not happen.
**Root cause:** not "weak models ignore hints" — the channel went silent at exactly the wrong
moment. Since auto-advance (1.11.0), every mid-loop `DONE` response carried its order in
`message` ("task N has been started for you — do that work NOW"). Across a plan the model learns
that `message` is where its next instruction lives, while `next_action_hint` repeats similar
wording every turn and fades into background. On the **last** `DONE` there is nothing to
advance into, so `message` was `None` — the one response in the loop that said nothing, arriving
at the one moment when declaring victory is the cheapest continuation available to the model. It
was not overriding an instruction; it was filling a silence.
**Fix:** `_finish_task` always states the next step. All tasks done + `AWAITING_COMPLETION` asks
for the completion report explicitly (`request_user_approval`, `decision='ASK_USER'`, per-task
`plan_summary`, plus "do not declare success yourself"); `COMPLETED` asks for the final answer.
`advanced is None` is deliberately **not** treated as "the plan is finished" — with
`auto_advance` off, tasks can remain — so that case names the next task instead. The agent
prompt (Phase 3) now also names `message` as an instruction channel in R4/R7, since the fix
otherwise depends on the model reading a field the prompt never mentioned.
**Lesson (D17 below):** the same reading applies to a *state*, not just a channel — DRAFTING
with every task DONE was a sentence the protocol had no grammar for.

**Lesson:** in a redundant protocol, a channel that carries orders is also making a promise, and
its **absence is read as content**. `None` was not neutral — it meant "no further orders" to a
model that had been trained by the preceding turns to expect one. Whenever an instruction field
can go empty, ask what the emptiness says at that exact state, especially at the last step of a
loop where the model's own priors already point at stopping.

<a id="d17"></a>
## D17 — Revising a completion report made the model useless (1.13.0)
**Symptom:** reported from the field. `계획 → 승인 → 실행 → 완료 보고 → 완료 승인` runs cleanly on
a small model. The moment the human presses **수정 요청** on the *completion report*, the same
model falls apart: it re-runs tasks it already finished, or fires evidence-free `DONE` at each
one and loops on `MISSING_RESULT_LOG`, or tries to answer and is blocked by `execution_guard`.
The one thing it never does is the fix the human asked for.
**Root cause — not the model. Six steps, each individually defensible:**
1. The page offered no per-task comment on a completion report (`perTask` required
   `phase==='PLAN'`), and `record_decision` clamped any non-PLAN phase to `SCOPE_PLAN`. There
   was no way for the human to say *"only task 3"* about finished work.
2. `_mutate_revise` therefore always ran, sending the plan back to `DRAFTING` with every task
   still `DONE` — `plan_status=DRAFTING, progress=7/7 done`, a state the protocol has no grammar
   for.
3. With no targets, `_status_action`'s DRAFTING branch gave the *generic* hint. **The human's
   sentence appeared in no instruction field at all** — only once, in `user_comment`, which is
   three turns back in a small model's context by the time it acts.
4. `task_updates` was refused (`REVISION_NOT_REQUESTED`), so the only legal move was a full
   `task_list`.
5. Finalizing replaces `plan.tasks` wholesale — **every `result_log` was deleted**. It survives
   in `superseded_tasks`, which no response ever carries, so the model can never see it again.
6. Re-approval of a byte-identical plan, then all N tasks to be redone under the ordering and
   evidence guards.
**Fix:** completion revision became **rework**, not re-planning. Per-task comments are enabled
for `PHASE_COMPLETION` (the clamp now only catches an entry with *no* phase — the rolling-restart
case). `_mutate_no` routes on `plan.status`: `AWAITING_COMPLETION` + targets → `_mutate_rework`,
which reopens only the named tasks (`PENDING`, `revision_note` set, `previous_result_log` kept so
the redo is not blind), leaves every other task `DONE` with its evidence, and returns the plan to
`IN_EXECUTION` **without re-approval** — the task list never changed, so re-approving it is
ceremony that costs a weak model two turns and a chance to derail. `_status_action` leads with
the human's own sentence and forbids re-planning; `_rework_suffix` repeats it wherever a task is
handed over, including auto-advance. The whole-plan escape hatch survives for add/delete/reorder,
but now carries evidence across the redraft (`_carry_evidence`, matched with `title_key`).
**Why nothing else had to change:** reopening task 3 leaves 1–2 `DONE`, so `can_start_task`,
`unfinished_before`, `current_task`, `_auto_advance` and `all_done` all keep working untouched —
a reopened task is simply the next `PENDING` one. The machinery was already right; only the
transition into it was wrong.
**Second-order hole closed by the fix:** if a redraft carries *every* task, approving it would
leave an `APPROVED` plan with nothing to run and `next_action = ANSWER_USER`, skipping the
completion gate entirely. `_mutate_approved` now routes an all-done approval to
`AWAITING_COMPLETION` instead.
**Lesson:** one button meant three different things (*this plan is wrong* / *you missed a step* /
*this output is wrong*), and the state machine only implemented the first. When a control is
reachable from two states, ask what it means in **each** — a shortcut that is merely wasteful
before execution becomes destructive after it, because by then there is work to destroy.

<a id="d18"></a>
## D18 — The human was asked to certify evidence ending in `...` (1.13.1)
**Symptom:** on the approval page, every task's `result_log` was cut mid-sentence with a
trailing `...`. The full text was in `plan_state.json` the whole time.
**Root cause:** `Task.brief` capped `result_log` at 200 characters, documented as "compact form
sent to the LLM — capped to protect context". That reasoning was sound for the audience it named
and wrong about who the audience actually is: `handlers._wait_for_human` passes
`plan.tasks_brief()` straight into `open_request`, so the **approval page is built from the same
dict**. The completion gate exists so a human can check whether claimed work is real, and it was
showing them the first sentence of the claim. The two surfaces had also drifted:
`render_completion_report` (the text the model echoes into chat) used `result_log` directly and
was never truncated, so the chat transcript was complete while the page a person actually decides
on was not.
**Fix:** the cap is gone. Both surfaces render the stored text. `previous_result_log` — added in
1.13.0 for rework — had the same split and was likewise only in the text report, so the page rows
now show `↻ 요청하신 내용` / `이전 결과` / the new outcome together, which is what makes a
reworked task checkable in one glance.
**If context ever really is the problem:** cap where evidence is **written** (a maximum beside
`min_result_log`, refused at `update_task_progress` with a corrective hint), never where it is
read. A read-side limit silently disagrees with what the store holds, and the disagreement lands
on whoever is furthest from the code.
**How it was found:** not by a test — by driving the whole lifecycle through a real stdio MCP
server with a real browser on the approval page and *looking at it*. Every assertion in the suite
was green; none of them said "a human can read this".
**Lesson:** a truncation is a lie about your own data, and it is told to whichever audience you
were not picturing. When one serializer feeds both a model and a person, the person's constraints
win — they cannot ask a follow-up question.

<a id="d19"></a>
## D19 — A rework could be "finished" by resubmitting the rejected outcome (1.13.2)
**Symptom:** none in the field — found by scripting a model that ignores every hint and seeing
what the server physically stops. Most routes were already closed (see the table in
[06](06-human-in-the-loop.md#rework-1130)): an accepted `DONE` task cannot be restarted or
overwritten, and `plan_and_think` short-circuits on an approved/running plan, so neither a fresh
`task_list` nor `task_updates` can reach the task list or its evidence.
**The one open route:** report the reopened task `DONE` with the *same* `result_log` it already
had. Accepted, plan moves to `AWAITING_COMPLETION`, and the human is shown a "reworked" task
whose outcome is identical to the one they rejected a minute earlier. For a weak model this is
the cheapest possible continuation — the text is right there in `previous_result_log`.
**Fix:** `REWORK_NOT_DONE`. A reopened task (`revision_note` set) reporting evidence that
normalizes equal to its `previous_result_log` is refused, with a hint that quotes what the user
actually asked for and adds the honest alternative — *"if you believe the original was already
correct, say so to the user instead of reporting it as redone."* Matching is on normalized text,
so whitespace or case cannot launder it. Scoped to reopened tasks: an ordinary plan has no
rejected outcome, and two tasks that legitimately produce the same sentence must still pass.
**Lesson:** adding a field for the model to read (`previous_result_log`, 1.13.0) also hands it
the perfect forgery. Every piece of context you give a weak model to help it do the work is
equally a way to *look* like it did the work — so when you add one, ask what the laziest
possible use of it would be, and close that first.

<a id="d20"></a>
## D20 — the model could approve its own plan (1.14.0)

**Root cause:** `_approve` guarded on `plan.approval.requested_at`, which answers "was this
version ever shown to a human?" — not "did a human answer?". That field is set *because* the
server is waiting, so the guard was at its most permissive at exactly the moment the model was
most likely to guess.
**Symptom:** none observed, but the route was fully open: `request_user_approval(decision=
'APPROVED')` from the model unlocked execution with nobody having clicked anything. Every other
layer holds (`execution_guard` refuses tasks while `AWAITING_APPROVAL`), which is precisely why
this was invisible — the model did not need to break the execution gate, it could just open it.
**Fix:** while an undecided request for this plan id *and* fingerprint is live in the approval
store, a model-sourced `APPROVED`/`REJECTED`/`REVISE` is refused with `APPROVAL_PENDING` and
audited as `self_approval_refused`. The store is the authority, not the plan record: the request
lives there, it is shared across processes, and it is withdrawn the instant a real decision
lands — so a genuine click is never blocked (`_apply_late_decision` runs first in `dispatch`).
**Lesson:** "was the question asked?" and "was it answered?" are different questions, and a
field that tracks the first will always look most permissive while you wait for the second. When
a guard protects against the model inventing an input, check the channel the *human* uses, not
a flag the server set on the model's behalf.

<a id="d21"></a>
## D21 — the heartbeat bet, and the swallowed cancellation (1.14.0)

**Root cause:** the blocking wait extended past the client's 60 s request timeout by sending
`notifications/progress`, on the documented assumption that `resetTimeoutOnProgress` defaults to
`true` and no `maxTotalTimeout` is set. That option **defaulted to `false`** in the TypeScript
SDK and was flipped later ([typescript-sdk#849]) — and it is a per-request option the *client*
passes, so a server can neither set it nor observe it. Separately, `notifications/cancelled` was
swallowed with the other notifications, so the server never learned when a client gave up.
**Symptom:** the tool call dies at 60 s with a heartbeat thread still ticking. The client
discards the result ("No result received from client-side tool execution"), the conversation
breaks mid-approval, and whatever the human clicks afterwards only lands if they type another
chat message. Meanwhile the server held the wait — and its thread — for up to the full 900 s
for a reply nobody would ever read.
**Fix:** chunked waiting. One call now lasts at most `call_budget` (45 s) regardless of
heartbeats, and ends in an `APPROVAL_PENDING` response telling the model to call straight back;
the human's 900 s budget is measured from the request's `created_at` so it spans slices and
restarts. `notifications/cancelled` is routed to the waiting call through an in-flight registry
keyed by `str(request_id)`, unblocks it, and records the observed limit in `client_caps.json`
so later slices shrink under it. The heartbeat is still sent, but nothing depends on it.
**Lesson:** never build a safety guarantee on a switch the other side owns — especially one you
cannot read back. And a notification you "safely ignore" is often a measurement you are
throwing away: cancellation was the only direct evidence of the one number that mattered.

<a id="d22"></a>
## D22 — a new browser tab per approval, and a rebuild that ate what you typed (1.14.0)

**Root cause:** two independent bugs that only became painful together. `_surface` called
`_open_browser_once` on every request, and that function never checked the `_opened_once` flag
it is named for — the guard lived only in `start()`. Meanwhile the page rebuilds its entire card
list (`root.innerHTML = ...`) whenever the queue signature changes, and per-task comments lived
only in the DOM.
**Symptom:** each approval request opened another window. A human typing a comment in tab 1 got
a fresh empty tab 2 for the next request; submitting from tab 2 silently discarded what they had
written. Even in a single tab, a *second session* asking for approval was enough to wipe a
half-finished comment with no trace. Chunked waiting would have made this fire every 45 s, since
each slice re-published the request under a new uuid.
**Fix:** three parts. `publish` reuses an undecided entry when plan id and fingerprint match, so
a slice never changes the page signature (and `created_at` is preserved, so the total budget can
actually expire). Drafts moved to `localStorage` keyed by request id, restored on every render,
mirrored across tabs by a `storage` listener, and cleared only after a decision posts
successfully. `_surface` skips opening a browser when a tab polled within the last 10 s, and
`_open_browser_once` honours its flag. (That last clause was itself the next bug — see D23.)
**Deliberately not fixed with partial rendering,** which was the obvious repair: keeping DOM
nodes per request would let two tabs drift apart, and the human would submit from whichever tab
happened to lack their text. Keeping the full rebuild and moving the *state* out of the DOM
preserves "every window shows the same thing" — and extends it to drafts, which the old code
never had.
**Lesson:** when re-rendering destroys user input, the instinct is to re-render less. The better
question is why the input was somewhere a re-render could reach. Also: a function named
`_open_browser_once` that opens the browser every time is exactly the kind of bug a reader skims
past, because the name asserts the invariant the code forgot.

<a id="d23"></a>
## D23 — close the approval window and it never comes back (1.14.1)

**Root cause:** the D22 fix overshot. `_opened_once` is a **permanent** latch: the first
successful `webbrowser.open` sets it, and `_open_browser_once` returns early forever after.
`_surface` already had the correct guard — `page_is_being_watched()`, which expires — so the
latch added nothing except an unrecoverable state.
**Symptom:** found in live testing, not by the suite. Suppressing a duplicate tab worked; the
inverse did not. Close the approval window and every later request surfaces nothing at all —
the log line still says `HUMAN APPROVAL NEEDED`, the agent keeps slicing its 45 s waits, and the
human sits in front of a browser with no page, waiting on a window that will never open. It
ends when the 900 s budget expires. Chunked waiting makes it worse than it looks: the retries
that would have reopened the tab are exactly the calls the latch silences.
**Fix:** replace the boolean with `_last_open_at` and suppress for `OPEN_GRACE_SEC` (10 s)
instead of forever. That grace covers the only real gap — a browser that has been launched but
has not polled yet — and then lets go. Both suppression rules now expire, so any state the
server ends up in is one it can leave. `start()` calls the same guarded function rather than
reproducing the check.
**Lesson:** the two tests written for D22 both asserted *suppression* (`_opened == 1`), and
both passed against a latch that could never release. A test that a thing does not happen is
only half a test; the missing half is that it happens again once the reason expires. When a fix
for "too often" lands, ask what now makes it happen *at all* — and prefer a timestamp to a
boolean whenever the condition being tracked is one the world can undo.

<a id="d24"></a>
## D24 — a new window every 45 seconds, at a human already looking at the page (1.14.2)

**Root cause:** the D23 fix put the whole weight on `page_is_being_watched()`, and that
function was process-local. `_last_poll_at` is set by the HTTP handler, so only the instance
that *owns* the page ever updates it; every other planning-mcp instance on the same state
directory is a peer whose counter stays at zero forever. And the instance that decides whether
to open a browser is whichever one is **holding the approval request** — routinely a peer. The
old code carried a comment admitting this and calling it safe: *"the worst case is one extra
tab, not a request nobody sees."* That was only true because the permanent latch capped it at
one. Remove the latch and the same blind spot fires on every slice.
**Symptom:** found in live testing, immediately. Two planning-mcp processes were running
(confirmed: PID 22412 held `127.0.0.1:8765` with the browser connected to it; the peer served
the tool calls). A new browser window every 45 seconds — one per slice of the chunked wait —
in front of a human who had the page open the whole time. Strictly worse than D23.
**Fix:** liveness moved to the state directory like everything else that is shared. The
handler writes `page_seen` (throttled to 2 s, unlocked and non-atomic — a lost write costs one
stale reading in a direction that is already bounded), and `page_is_being_watched` takes the
max of that and the local counter, so a fresh poll still counts before it is written out. The
launch grace also backs off exponentially when a launch never produces a poll, since
`webbrowser.open` returning `True` does not mean a window appeared.
**Lesson:** three fixes in a row to the same six lines, each correct about the bug in front of
it and blind to the state it left behind. The through-line is that *this server is
multi-process by design* — plans, decisions and locks were all shared through the state
directory, and page liveness was the one fact still kept in a local attribute. A comment
explaining why a known-wrong value is tolerable is a load-bearing assumption; when the code it
was written against changes, that comment is where the next bug is. Tests would not have caught
this either: every browser test used a single `ApprovalServer`, so the peer — the whole
deployment topology — was never in the picture.

<a id="d25"></a>
## D25 — a thinking model could plan forever (1.16.0)

**Symptom (field):** Zed and Goose driving a mid-sized CoT ("thinking") model. The model fell into
its own self-verification - "wait, let me reconsider" - and never got out of planning. Observed in
both places it can happen: inside a single thinking block (no tool call ever emitted) and as an
endless run of `plan_and_think` calls. Not reproducible from the development machine.
**Root cause - not one bug, five doors, each individually defensible:**
1. **No exit was ever named.** Thinking steps were unbounded, and every step was answered with one
   instruction: "call plan_and_think again with step_number=N+1". Forty `need_more_thinking=true`
   calls were all accepted. For a model whose habit is one more check, one more step was always
   the cheapest continuation - the D16 lesson (silence is read as content) in a new place.
2. **Re-thinking pulled the plan out from under the human.** `plan_and_think` on a plan
   `AWAITING_APPROVAL` - request open on the page - put it back to `DRAFTING` and withdrew the
   request. A model reconsidering mid-approval ran finalize -> reconsider -> finalize laps.
3. **Re-thinking after the last task deleted the evidence** - D26 below.
4. **"Plan before answering ANY request" vs `ANSWER_USER`.** After the completion report the server
   says "write the answer"; the tool description, the MCP `instructions`, and the deployed prompt
   (Variant A: "No exceptions ... if you are about to type an answer, STOP and call
   plan_and_think") said plan first. A weak model shrugs; a reasoning model resolves the conflict
   in favour of the stricter rule and plans the same goal again - a new plan, a new approval, the
   same place, forever.
5. **Contradictions everywhere else.** One `request_user_approval` description for every mode:
   "ASK_USER, then STOP" and "after the user replies in chat, report APPROVED", while the default
   chunked mode's responses said "call again at once, write nothing" and refused any APPROVED the
   model sent. Plus "think step-by-step", "one idea per call", "you may raise this number later",
   `revises_step`, and about fifty MUST/NEVER/STOP directives - each a constraint to re-verify
   compliance against on every decision.
**Fix (1.16.0):** thinking budget per drafting round (standard 8, reasoning 2) with the exit named
first in every hint; the model's latest `task_list` kept as a draft, and when the budget runs out
the server **submits the draft to the human instead of refusing**; a finalized plan is not
reopened by `plan_and_think` (redirected), and any call on a plan whose request is open **waits on
the human** like the approval call does, with the model's thought shown on the card as an agent
note; a goal completed in the last 10 minutes is answered from its results, not re-planned; a
**circuit breaker** (no progress for 12 calls, the same call 3 times, the same error or a turned-away
re-plan 4 times, a goal reworded and restarted 3 times, a budget spent with no draft) pauses the
plan and puts a halt card on the approval page - approve the draft / continue with a direction /
cancel; a `reasoning` profile whose `plan_and_think` records the plan in one call; descriptions
generated per approval mode; the prompt cut to ~50 lines with every contradiction removed and the
three copies (agents.md, README, Phase 3) pinned equal by a test; `clientInfo`, `gap_sec` and
reconsider-word counts in the audit log, read by `tools/loop_report.py`.
**What the server still cannot do:** stop a loop inside one generation. It removes the
instructions that fed it and makes sure a cut-off generation resumes from a saved draft; bounding
the generation itself is host configuration (sampling, max tokens) - see
`docs/thinking-model-hosts.md`. Whether that is enough is a field question, and the audit log now
records what is needed to answer it.
**Lessons:**
- **A reasoning model treats an unresolved contradiction as a task.** Every pair of instructions
  that disagree - in the prompt, the tool description, the response - is a loop waiting for a
  model diligent enough to try to satisfy both. Weak models were never diligent enough to expose
  them.
- **Verification already had an owner: the human.** Asking the model to verify as well gave it a
  job with no definition of done. "It does not need to be perfect - the user reviews it" is not
  politeness; it is the stopping rule.
- **For a model that reconsiders, a refusal is not a stop** - it is one more thing to reconsider.
  Where the server can, it hands over a fait accompli (the draft is submitted, the call waits on
  the human) rather than an error to reason about.

<a id="d26"></a>
## D26 — re-thinking after the last task deleted every result_log (1.16.0)

**Symptom:** none in the field; found while planning D25, by scripting what a looping model would
send after its last DONE: `plan_and_think`, then a final `task_list` (planning "the final
answer").
**Root cause:** `plan_and_think` redirected only `APPROVED`/`IN_EXECUTION` plans. An
`AWAITING_COMPLETION` plan fell through to the generic branch, which set `DRAFTING` - the state
D17 called a sentence the protocol has no grammar for: drafting, with every task DONE. Finalizing
then replaced `plan.tasks` with the new list, and since `rework_from_completion` is only set by a
*human's* revision, `_carry_evidence` never ran: every `result_log` vanished into
`superseded_tasks`, which no response carries. The plan went back to `AWAITING_APPROVAL` for a
one-task list ("Write the final answer"), and the completion report the human should have seen
never existed.
**Fix:** `plan_and_think` on `AWAITING_COMPLETION` is redirected to the completion report and
changes nothing (or, with the report open on the page, waits on the human).
**Lesson:** D17 closed the *human's* door into "DRAFTING with every task DONE". The model's door
was still open, one branch away. When you close a path into a bad state, enumerate every
transition into that state - not only the one that was reported.

<a id="d27"></a>
## D27 — a second approval put the recommendation back over the human's pick (3.0.0)

**Symptom:** found in the browser check of 3.0, not by the suite. A plan whose task 2 the human
had approved as **B** was repaired after task 3 failed; on the re-approval page task 2 still read
as B, but after the click the completion report showed it as the *recommended* option - title
changed back, badge `권장안` - on a task that was already `DONE` with evidence of having been
done the B way.
**Root cause:** `_apply_choices` (2.0.0) ran on every approval and read "no pick for this task"
as "the recommendation": `index = picks.get(task_id, 0)`. That is right the first time. But the
page only offers a choice while it is undecided (`t.chosen == null`), so a *second* approval of
the same plan carries no pick for it by design - and the default overwrote `chosen` and `title`.
In 2.0 a second approval happened only when an approval expired (TTL) and was re-asked, which is
the path this page listed under "where the next bug probably is" and nobody had driven. Local
repair made a second approval routine, so the bug could no longer hide.
**Fix:** a task whose choice is already decided keeps it unless a pick for it arrives, and a
`DONE` task is never re-decided at all. `TestAPickSurvivesReApproval` covers both ways a plan is
approved twice (after a repair, after an expiry) and a pick sent for finished work.
**Lesson:** a default that is correct for the first occurrence of an event is a silent overwrite
on the second. When a new feature makes a rare path common, re-read every "if absent, assume..."
on that path - and note that the list of suspected seams was right; it just had not been tested.

<a id="d28"></a>
## D28 — one failed task threw away the work of the tasks before it (3.0.0)

**Symptom:** none reported; found while reading the failure path for the 3.0 design. A plan that
failed at task 3 of 5 answered `BLOCKED` → "re-plan around this failure", the model sent a new
`task_list`, and tasks 1-2 came back `PENDING` with their `result_log` gone - to be done again,
or (worse) left out of the new list, so the completion report the human finally certified no
longer mentioned the work the first half of the plan had done.
**Root cause:** not an accident - `_carry_evidence` says "an ordinary re-plan, after a failure,
still drops the old evidence, which is correct there", and for a *whole* re-plan it is: a new
task list is a new plan, and nothing guarantees an old result still means anything in it. The gap
was that a whole re-plan was the **only** move available. 1.10 gave the human a way to change one
task and keep the rest; 1.13 gave them a way to redo one task and keep the rest; the model, on
the one occasion it has a legitimate reason to change one task, had neither.
**Fix:** a `FAILED` task is flagged exactly as a human's comment would flag it
(`pending_revision` with `origin: "failure"`), and the model repairs it with the `task_updates`
it already knows. Finished tasks are out of reach (an edit to one is dropped with a note); the
failed task *must* be rewritten (`REVISION_INCOMPLETE` otherwise - approved with a `FAILED` task
in it, a plan can never finish); the human re-approves, seeing the old wording and the reason.
A whole `task_list` is still accepted, at its old cost, and audited `repair_ignored`. See
[04](04-state-machine.md#local-repair-300).
**Lesson:** D17's lesson again, from the model's side: when the only way to express a small
change is a large one, the large one's side effects become the small change's cost. Check that
every actor who can legitimately want a narrow change has a narrow move.

<a id="d29"></a>
## D29 — a removed plan's id was handed to the next plan (3.0.0)

**Symptom:** found by the first run of the eviction tests. `test_starting_the_same_goal_again`
asserted that the plan created after an eviction had a new id; it had the evicted plan's.
**Root cause:** `Store.next_plan_id` computed "how many of today's plans exist, plus one". That
is only unique while plans are never removed. Retention pruning already removed finished plans
(a model holding a finished plan's id could, later the same day, read a different plan under
it), but nobody had noticed because pruning needs more than `max_plans` plans. Eviction removes
a plan and creates one in the same call - so the displaced plan's id went straight to the plan
that displaced it. The conversation coming back for the old plan would have been routed, by
explicit `plan_id`, onto another conversation's brand-new plan: tasks, approval and all. The
tombstone that exists to prevent exactly that (`State.evicted`) would have been shadowed by
the live plan of the same id.
**Fix:** ids are one past the highest ever issued that day - over live plans, remembered
evictions and a persisted `last_plan_id` - so removal of any kind can never free one.
`TestAnIdIsNeverReused` covers eviction, many evictions in a row, the remembered list being
empty, retention pruning, and a pre-3.0 state file.
**Lesson:** an identifier derived from the *current contents* of a collection is unique only
until something is removed. The moment a feature deletes, re-read every place that counts.

## D30 — a decision made between two calls was undone by the call that collected it (3.1.0)

**Symptom:** found by the first test of the new flow that waited, got `APPROVAL_PENDING`,
had the human confirm, and called `request_user_approval(ASK_USER)` to pick the decision
up: the plan came back `AWAITING_APPROVAL` instead of `COMPLETED`, with a fresh *plan*
request on the page for work the human had just certified. Reproduced on 3.0.0 unchanged -
in `return` mode it is what happens every time the human answers a completion report. Its
twin: a plan sent back for changes between two calls was shown again, unchanged, and the
response carried neither `DRAFTING` nor the user's comment - the model never learned it had
been asked to change anything, and the human was asked the question they had just answered.
**Root cause:** `_apply_late_decision` runs at the top of every call and applies whatever the
human clicked since the last one. `_ask_user` then ran as if nothing had happened. It
answered `APPROVED` / `IN_EXECUTION` ("already approved"), `CANCELLED` and `BLOCKED`, and
treated every other status as "a plan to ask about" - so `COMPLETED` and `DRAFTING` fell
through to `set_status(AWAITING_APPROVAL)` and a new request. In `chunked` mode the window is
the gap between two slices; in `return` mode it is the design ("when the user writes to you
again, call this tool again: that collects their decision").
**Fix:** `_ask_user` answers a `COMPLETED` plan with the confirmation, and a `DRAFTING` plan
that has tasks with what the human asked for - `user_comment`, `revision_scope`,
`revision_targets`, the fields `_revise` returns when the waiting call itself collects the
decision. Neither opens a request. `TestADecisionMadeBetweenTwoCalls`, including the 3.0
flow.
**Lesson:** "collect, then carry on as before" is only safe if *as before* re-reads the state
the collection just changed. A handler that runs after a mutation it did not make has to
answer every status on purpose; a fall-through there is a transition nobody designed. And a
path that is rare under the default (`chunked`) but ordinary under another mode (`return`)
needs its own test in that mode - the default suite will never walk it.

<a id="d31"></a>
## D31 — a stop the agent never collected left its run card on the page (3.2.0)

**Symptom:** reported by the user on 3.1.0. An agent hit an error in the middle of a plan and
stopped. Its run card stayed on the approval page with the task 진행중; the human pressed
멈춤, the card said the stop was asked for, and nothing else happened - there was no button
left that could make the card go away.
**Root cause:** both run-card controls are requests applied at the agent's next task report
(by design: the server cannot interrupt a tool that is running, and a stop is only safe
between tasks). Nothing in that design covers an agent that never reports again. The only
way out was the approval TTL (30 minutes idle), which nobody on the page could see.
**Fix:** a third control, 계획 강제 취소 (`CANCEL`), that does not wait for the agent. The
card leaves the page when it is pressed; the plan is closed on the next tool call of any
kind from any session (`_apply_run_cancels`), and an agent that comes back gets
`PLAN_CANCELLED`. `TestForceCancel`, plus board, page and real-endpoint tests.
**Lesson:** a control that is applied "when the other side next speaks" needs a way out for
when it never does. Every request the human can make of an agent should be answerable
without that agent.

<a id="d32"></a>
## D32 — the "agent stopped waiting" chip was taken off by the next poll (3.1.0)

**Symptom:** found while building sample data for the page, not reported. A request whose
agent had stopped waiting showed its amber chip (에이전트가 대기를 멈췄습니다 · … 채팅창에
메시지를 입력하시면 진행이 재개됩니다) for one poll; seconds later it was gone, one card at a
time, until no card on the page said it - and the human lost the one hint that deciding
needs a nudge in chat to resume.
**Root cause:** since 3.1.0 `draw()` found the idle text it replaces with
`root.querySelector('.idle')`. The chip's classes are `chip idle`, so once cards were on the
page that query found the first chip instead and removed it, on every poll.
**Fix:** both lookups take only a direct child of `#root` (`':scope>.idle'`).
**Lesson:** a class name used for two things is a selector that matches both. Source pins could
not have shown it - the chip's code was there; the page just took the chip away. It showed up
by drawing fixed sample data for every card and comparing two captures of the same page taken
seconds apart: the same card had its chip in one and not in the other.

<a id="d33"></a>
## D33 — what the server confirmed was green text on a green bar (3.0.0)

**Symptom:** found by opening a real completion report after the page rebuild. Every line
of a file the server confirmed (✔ … · 이 태스크 중 생성/변경됨, ✔ … · 폴더가 있음) showed as
a solid green bar with nothing readable on it - on the one part of the report that is not
the agent's word.
**Root cause:** the line's tone is the class `ok` (`ck ok`), and the approve button's rule
was a bare `.ok{background:green;color:white}`. `.ck.ok` then set the text to the same
green. Since 3.0.0; the rebuild kept it exactly, because it was checked against the old
page, not against what a page should look like.
**Fix:** the decision buttons' rules name the element: `button.ok`, `button.no`,
`button.rev`. Only the three check lines' backgrounds changed on the fixtures page.
**Lesson:** the second class-name collision on this page after [D32](#d32). Equivalence with
the old page proves a refactor changed nothing - including nothing that was wrong. Someone
still has to look at the real page.

<a id="d34"></a>
## D34 — a label that began with a backtick could not be drawn (3.3.0, before release)

**Symptom:** none in use - found before release by parsing every canonical text the guard
produced (the lint corpus plus a fuzz run, 610 texts) with the bundled mermaid.js. 12 failed,
all `N1["`..."]`.
**Root cause:** in Mermaid `"`` ` `` opens a Markdown string that must close with `` ` ``"`. The
guard escaped `" < > #` but not the backtick, so a label the model began with one was
canonical by the guard's own regex and still a parse error.
**Fix:** `` ` `` is written `#96;`. The rerun: 611 of 611 parse.
**Lesson:** the guard's promise is "what reaches Mermaid parses". A test that checks the
guard's output against the guard's own idea of canonical cannot keep that promise; only the
real parser can. Rerun the check whenever `escape_label` or the emitted syntax changes, and
whenever mermaid's version moves.

<a id="d35"></a>
## D35 — a state file held by another program cost every plan in it (found after 3.3.1)

**Symptom:** approved plans gone, with no error in any response. Seen once as a one-off test
failure during 3.0; reproduced on 2027-01-02 with real Windows file locks.
**Root cause:** `Store.load` handled "could not read" like "could not parse". If the holder
allowed renames, a good file was quarantined. If it allowed nothing, the rename failed too,
`load` still returned an empty state, and the next save replaced the good file with it -
leaving no copy at all.
**Fix:** an `OSError` is retried for 1 s (`READ_RETRY_SEC`), then raised as `StoreReadError`
with the file untouched; dispatch turns it into `INTERNAL_ERROR` + resync hint. Only content
that does not parse is quarantined. The loop breaker's read after a call is exempt: that work
is already saved, and calling it failed would make the model repeat it.
**Lesson:** "I could not look" is not "there is nothing there". A fallback value that is also
a valid state will sooner or later be saved as one.

<a id="d36"></a>
## D36 — an unreadable approval queue read as "nobody is being asked" (found after 3.3.1)

**Symptom:** none reported; reproduced while closing D35, by refusing reads of one file at a time.
- **The model could approve its own plan.** The guard of [D20](#d20) asks the queue whether a
  human is looking; an unreadable queue answered no, and the model's `APPROVED` was accepted.
- Any write after such a read dropped every other open request and uncollected decision, and a
  refresh of the run board dropped a stop the human had asked for.
- The page was told "nothing is pending", took its cards down and deleted half-typed comments.
- A decision taken off the queue just before the plan could not be read or saved was lost, and
  the human was asked again.

**Root cause:** D35's, in `approval.json` and `runs.json`; and a decision was consumed before the
change it causes was on disk.
**Fix:** both files go through `read_shared` and raise `StoreReadError`. Operations that change a
file then do nothing and say so (`_unless_unreadable`); questions let the error through, so the
call fails closed. A task's DONE is still recorded, but the next task is not started for it. The
page gets a 503 and keeps its screen. A decision whose plan was not saved goes back on the queue
(`put_back`; `decision_put_back` in the audit log) and the next call collects it.
**Lesson:** a guard that falls back to "allow" when it cannot look is off exactly when it is
needed. And fix the class, not the file: D35's shape was in three files.

<a id="d37"></a>
## D37 — one click was applied again and again (found after 3.3.1)

**Symptom:** none reported; reproduced with a real lock that allows reading `approval.json` but not
replacing it. An approval that had expired ran without being asked again; a request for changes
threw out the redraft that answered it; the loop breaker never counted the repeated calls.
**Root cause:** `ApprovalStore._take` handed the decision over without checking that removing it
had been saved. While the plan's fingerprint stayed the same, every call found it again - and a
late decision is applied before expiry is checked, which renewed the approval.
**Fix:** a decision that cannot be removed is not applied. A waiting call polls again. Any other
call fails with `StoreWriteError` instead of continuing as if there were no decision: a decided
request no longer counts as pending, so the model's own APPROVED would pass over the human's
REJECTED.
**Kept on purpose (decided 2027-01-02):** an approval clicked but never collected has no expiry of its own. Whenever the next
call comes - 30 days later in the test - it is applied as if fresh, lock or no lock.
Expiring it after `approval_ttl` would make a human who approved and stepped away approve twice.
**Lesson:** consuming is a write. Act on what was taken only once the taking is on disk.

[typescript-sdk#849]: https://github.com/modelcontextprotocol/typescript-sdk/pull/849

## Where the next bug probably is

Judging by the pattern (bugs cluster in untested seams and failure paths), the thinner-covered
areas still are:
- **Choices meeting other features (2.0.0)**: a choice on a task the human then sends back for
  rework from the completion report, and a targeted revision of a task that offered a choice
  under the page's per-task review. The third path listed here until 3.0 - a plan approved a
  second time - was a real bug ([D27](#d27)).
- **The contract meeting other features (3.0.0)**: a criterion the human wrote on a task that is
  then rewritten twice; a repair on a plan with a rework already in flight; file checks when the
  allowed folder is on a share that disappears mid-plan (the check is bounded and reports
  `unknown`, but only the unit path is tested, not a real stalled share); `claims_withdrawn`
  when the model corrects a path rather than dropping it.
- **The workflow meeting other features (3.3)**: a workflow revision with a choice still
  open on a task, or on a plan being repaired after a failure (the drawing is relabelled, not
  redrawn); two pages on different flags serving one state directory (only the owner's flag
  decides what the human sees); mermaid versions other than 11.4.1 (the D34 check must be
  rerun).
- **The run card meeting other features (3.1.0)**: a stop or a note asked while a rework
  from the completion report is in flight; a note on a plan whose remaining tasks offer a
  choice (a rewritten task drops its options); two server processes syncing the board at
  once (each derives it from the same state file, but only the single-process path is
  tested).
- **What a click does on the approval page** (`form.js`, `board.js`, `app.js`). The cards
  are tested by drawing them; what a click, a keystroke or a redraw does is pinned by its
  code and checked by hand in a browser, never run by a test. [D32](#d32) lived there. A
  test DOM, or a browser driven from the suite, would close it.
- `models.py` serialization round-trips at the boundaries (unusual `from_dict` inputs, huge task
  counts, retention pruning interacting with multi-plan).
- `config.py` env-var parsing (already partly covered, but not every coercion path).
- The **SSE session lifecycle** under abrupt client disconnects (queues left in `_SseSessions`).
- Interaction of **retention pruning** (`max_plans`) with **many active plans** — pruning must
  never drop an active plan (there is a test; extend it for the multi-plan case).
