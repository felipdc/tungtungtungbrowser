# Local browser diagnostics

Run the static diagnostic server on the same Linux host as x86Sim:

```sh
python3 scripts/serve_probe.py --output /tmp/browser-observations
```

Open the printed `phone_url` in Safari. The simulator shares host loopback.
The page executes its own normal JavaScript; the controller does not inject
scripts into other pages or change browser properties.

The server records submitted browser properties, request headers, canvas output
and native input callbacks. These are private runtime artifacts and must stay
outside the repository. `observations.json` is the completion marker; incomplete
submission directories remain evidence of failures. A callback or HTTP response
alone does not prove rendering: save a native screenshot as well.

Use `--request-log /tmp/requests-001.jsonl --max-request-records 1000` for a
bounded server-side journal. It records route labels, status, timing and delivery
completion, omitting URLs and submitted bodies. Existing files are not overwritten.
This measures local delivery, not external-page success or TLS behavior.

`api-workflow.html` provides a controlled DOM, input and JSON-response fixture.
`display-sequence.html` exercises display updates. Native input observations can
include trusted events and contact geometry; trust alone does not establish
physical-device fidelity. Prior QEMU-specific investigations remain in Git history
and do not qualify the x86Sim backend.
