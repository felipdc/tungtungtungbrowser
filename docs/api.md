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
guards to the inspected document. Native accessibility currently expects Safari's
English `Address` field label. Arbitrary text beginning with `-` is rejected by
the pinned CLI adapter.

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
