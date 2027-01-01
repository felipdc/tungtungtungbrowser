# tungtungtungbrowser

Native Safari automation on Linux using **x86Sim phones with CPU rendering by default**. Version 0.2
replaces the QEMU backend completely. Each phone has its own persistent iOS data,
Safari cookies, Inspector socket and optional proxy session. No GPU is required.

The controller drives Safari through native keyboard, touch and accessibility
controls. WebKit's native Inspector provides DOM, HTML, selectors and network
response bodies. Screenshots come from the simulator's composed display. The
controller does not inject page JavaScript or modify website TLS traffic.

## Quick start

Use an x86-64 Linux host with systemd user services. Ubuntu 24.04 is the tested
baseline. Start with 16 GiB RAM and enough disk for Apple's runtime and writable
phone data; shared runtime storage does not make live phones free in RAM.
See [setup](docs/setup.md) for packages and host configuration.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[pointer]'
bash scripts/build_runtime.sh
python -m tungtungtungbrowser runtime fetch 24B8117
python -m tungtungtungbrowser phone create --count 1
python -m tungtungtungbrowser phone start
python -m tungtungtungbrowser launch
python -m tungtungtungbrowser goto https://example.org/
python -m tungtungtungbrowser screenshot /tmp/phone.png
```

`build_runtime.sh` installs SHA-256-pinned Mobile Runner and x86Sim releases.
Apple's runtime is a separate download, subject to Apple's terms. Installation
and first boot can take several minutes. The source repository contains neither
runtime binaries nor Apple software.

## Capture a page

```sh
python -m tungtungtungbrowser capture https://example.org/ \
  --expect-text 'Example Domain' --output /tmp/capture-001
```

A capture opens an owned tab, optionally visits `--homepage` first, navigates to
the requested URL and saves HTML, a native PNG and a JSON manifest. Use
`--response-url 'https://example.org/api/*'` to retain matching response bodies.
Use `--expect-url` to require a final document URL glob and reject unexpected redirects.
At most 16 response bodies / 64 MiB are retained per capture.
Failed attempts retain their manifest and a best-effort native screenshot.
Output directories must be new. Capture completion is evidence collection;
validate HTTP status and actual data fields before calling a product successful.
A login page, challenge or API error is not a successful product capture.

## Python API

```python
import asyncio
from tungtungtungbrowser import Browser, InspectorSession
from tungtungtungbrowser.capture import capture

browser = Browser(phone='ttt-1')
asyncio.run(capture(browser, 'https://example.org/', '/tmp/capture-002',
                    expected_text='Example Domain'))

async def inspect_existing_tab():
    async with InspectorSession(browser=browser, url='https://example.org/') as page:
        print(await page.content())
        print(await page.document_url())
```

The capture's owned tab closes by default. Pass `keep_tab=True` if you need to
inspect it afterward. An existing-tab session never closes someone else's tab.
One controller owns a phone at a time; use separate Browser objects and phone
names for concurrency. A Browser object is one workflow, not a shared job queue.

## Multiple phones

Create the desired pool once; creating over an existing pool is rejected.
Each phone must be started explicitly. Phone names are `POOL-1`, `POOL-2`, etc.

```sh
python -m tungtungtungbrowser phone create --pool workers --count 10
python -m tungtungtungbrowser --phone workers-1 phone start --pool workers
python -m tungtungtungbrowser --phone workers-2 phone start --pool workers
python -m tungtungtungbrowser phone status --pool workers
python -m tungtungtungbrowser --phone workers-1 phone stop
```

Pool cloning is much cheaper on a filesystem that supports reflinks, such as Btrfs.
On other filesystems, clones can consume substantially more disk and setup time.
Measure simultaneous active pages on your workload before choosing density.
The [AWS CPU/GPU benchmark](benchmarks/aws-2027-01-01/README.md) compares measured
Shopee captures, resource use and cost across three to eight concurrent phones.
CPU rendering defaults to four llvmpipe threads, 12 display updates/second and
fast display fidelity. Set `LP_NUM_THREADS`/`SIMFB_HZ` before boot, or create with
`--full-resolution` for the normal display. These are per-process rendering
settings, not hard CPU quotas. CPU peaks during boot and complex pages are normal.

See [proxy setup](docs/proxy.md), [API and limits](docs/api.md), and
[migration from QEMU](docs/migration.md). The MIT license covers this source;
[third-party components](THIRD_PARTY_NOTICES.md) retain their own licenses.

## Optional GPU rendering

Set `TTT_RENDER_DEVICE=auto` before creating or starting phones to allow x86Sim to
select a Vulkan GPU. Set it to `cpu` for the default software renderer, or to a
stable GPU ID from x86Sim's `gpu list --json` output. Stop and restart existing
phones to change their renderer. Keep the setting consistent in worker services.

Install the host GPU driver first. Verify the running phone's GPU identity and
GPU utilization before treating a run as hardware accelerated. Auto selection
can fall back to software. Shared Metal helpers may live outside phone cgroups,
so include whole-host CPU/RAM and GPU memory when comparing capacity.
