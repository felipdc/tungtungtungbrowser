# API and limitations

`Runtime.create(count, pool=...)`, `start(phone, pool=...)`, `status(pool)` and
`stop(phone)` manage persistent phones. Creating a pool never resizes or replaces
an existing pool. Commands have bounded timeouts; a timeout after an input
request means its outcome is unknown. Input is never automatically replayed.

`Browser(phone=..., runtime=...)` exposes `launch`, `goto`, `tap`, `type_text`,
`press`, `swipe`, `screenshot`, `health`, `device` and `home`. `goto` with
`reuse_tab=True` verifies native Safari foreground identity and the address field,
then verifies typed text before submitting. For an existing tab, supply
`expected_url` and `expected_pid` or use `InspectorSession.goto` to bind these
guards to the inspected document. Native accessibility supports Safari's English
`Address` field and its native `UnifiedField` variant with the English search
placeholder; portrait orientation is required. Launch and address focus retry
bounded readiness reads, while dispatching each launch/key action only once.
An explicit native UI busy reply permits one retry of the snapshot read sequence,
including a fresh foreground check. Malformed replies and ambiguous ownership
remain errors. This retry does not repeat clicks, typing or navigation.
Changed foreground ownership still stops address input immediately. Arbitrary
text beginning with `-` is rejected by the pinned CLI adapter.

Use `InspectorSession(browser=browser, url=EXACT_URL)` for an existing tab or
`new_tab_url=LOCAL_STATIC_URL` for an owned tab. Multiple matching tabs are an
error; `page_id` can further disambiguate an existing page. Owned tabs close on
exit unless `retain_tab=True`. Cleanup refuses ambiguous or changed ownership
and reports its outcome in `tab_cleanup` / `cleanup_errors`.

Inspection methods include `content`, `document_url`, `query_selector` (CSS or
XPath strategy), `wait_for_selector`,
`wait_for_url`, `expect_request`, `expect_response`, `goto`, `reload`,
`screenshot`, `snapshot_rect`, and native selector `click`. See method
signatures and the contract tests for exact arguments. Response bodies are read
from WebKit Network events; no endpoint is fetched or replayed on the user's
behalf. Navigation initializes every provisional Inspector target so cross-site
transitions can continue.

Metadata, events, messages and bodies have bounded retention. DOM generations
invalidate stale node handles. A selector click uses Inspector highlight geometry
and native touch; its behavior depends on WebKit's native hit-testing support.
No `Runtime.evaluate`, synthetic DOM click or page-script injection is used.

A per-phone filesystem lease spans an Inspector workflow. Use one workflow per
Browser object. Separate processes/objects controlling the same phone fail fast;
different phones can run concurrently. This lock does not coordinate external
Mobile Runner clients. Phone state persists between captures, while owned tabs
are cleaned up. Production density depends on live page memory, rendering and
proxy traffic; runtime sharing alone is not a capacity guarantee.

The Python `capture` helper accepts an optional async `homepage_callback(session)`
for native first-visit interactions before product navigation. It runs after the
homepage settling interval within a bounded deadline; return JSON-serializable
action metadata for the manifest. Use native input/selector APIs, and verify the
actual page after each action. The helper never chooses consent or account actions
automatically. `expected_url` is a final URL glob; `expected_text` checks serialized
HTML, which can include hidden content. Neither substitutes for response validation
and review of the native screenshot.

Measure a running phone during a representative workload with
`python -m tungtungtungbrowser --phone ttt-1 measure --seconds 120 --output /tmp/resources-001.jsonl`.
The report gives average CPU cores, sampled whole-cgroup and anonymous memory
peaks, lifetime cgroup peak, memory-event deltas and host available RAM. One core
means one CPU-second per wall second. Shared host services are outside this phone
cgroup; leave host headroom. Keep cold boot and warm navigation recordings separate.
Changing the phone cgroup or its limits fails the run and preserves partial evidence.

Foreground, address-field and screenshot geometry reads use x86Sim's native
`info` / `focus` socket operations. `Browser.device()` returns process/focused-field
metadata, not a web accessibility tree. The upstream full `snapshot` command walks
web DOMs using isolated-world JavaScript; the controller deliberately avoids that
path. Use Inspector DOM methods for page inspection. Explicit calls to upstream
commands outside this API have their own behavior.

The optional async `page_callback(session)` runs once after the target URL and
response expectations settle, before HTML and screenshot capture. Use native
selector clicks there for dialogs that appear only on the destination page.
Its result is recorded as `page_actions`. URL, text and response expectations
are checked again afterward. The callback shares the capture deadline and is
never replayed automatically, including if it navigates or raises an error.
