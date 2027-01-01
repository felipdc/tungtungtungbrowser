# AWS CPU and GPU phone benchmark — 1 January 2027

**Use CPU rendering for the initial production fleet.** The finalized five-phone comparison costs **$0.0806 per allocated phone-hour on M7i.2xlarge**, versus **$0.1955 on G6.2xlarge with a verified NVIDIA L4**. The L4 costs 2.42 times as much per slot at the same tested concurrency. Hardware GPU rendering works, but these 8-vCPU GPU shapes did not demonstrate a density advantage that pays for their higher price.

Start the production pilot with **four active phones per M7i.2xlarge (8 vCPU, 32 GiB)**. Five is the denser tested configuration. Use the four-phone limit until a longer workload soak confirms that five can meet the required latency and memory targets. This is a hardware recommendation for a pilot, not a production success-rate guarantee. Shopee verification and session failures remain material.

## Measured comparison

| Instance / renderer | vCPU / GiB | Phones | Full captures | JSON OK | CPU mean / p95 | Peak host GiB | EC2 $/h | EC2 $/phone/h | + disk/IP $/phone/h |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| m7i.2xlarge / CPU | 8 / 32 | 4 | 6/8 | 6/8 | 3.43 / 7.47 | 14.73 | 0.4032 | 0.1008 | 0.1075 |
| m7i.2xlarge / CPU | 8 / 32 | 5 | 7/10 | 7/10 | 4.63 / 7.77 | 17.97 | 0.4032 | 0.0806 | 0.0860 |
| c7i.4xlarge / CPU | 16 / 32 | 7 | 7/14 | 8/14 | 6.32 / 14.00 | 27.06 | 0.7140 | 0.1020 | 0.1058 |
| m7i.4xlarge / CPU | 16 / 64 | 8 | 10/16 | 10/16 | 6.44 / 14.04 | 27.44 | 0.8064 | 0.1008 | 0.1042 |
| r7i.2xlarge / CPU | 8 / 64 | 5 | 7/10 | 7/10 | 4.80 / 7.83 | 17.97 | 0.5292 | 0.1058 | 0.1112 |
| g4dn.2xlarge / T4 | 8 / 32 | 5 | 4/10 | 5/10 | 6.74 / 7.95 | 20.01 | 0.7520 | 0.1504 | 0.1558 |
| g6.2xlarge / L4 | 8 / 32 | 5 | 4/10 | 6/10 | 5.17 / 7.86 | 20.01 | 0.9776 | 0.1955 | 0.2009 |

USD prices are Linux On-Demand in Ohio. A phone is a concurrently attempted browsing workflow, including attempts that failed. Dividing instance price by phone count yields an allocated active slot cost, not a guarantee that every slot produced a successful page. CPU is whole-host busy logical CPUs; p95 is the highest per-run p95 in that group. RAM is whole-host used working memory estimated with MemAvailable. All listed groups had **zero host/cgroup OOM kills**. See [results.csv](results.csv) and the [pricing snapshot](pricing.json).

The original C7i, R7i, M7i.4xlarge and T4 groups use revision 53e81a7 and recipe 1. The finalized M7i.2xlarge and L4 groups use revision 06d89db and recipe 2. This final pair shares the fixes, dialog handler and workload. Different proxy sessions and retained profile history still confound any claim that hardware alone changes Shopee acceptance rates.

Full capture requires a matching successful product JSON response, the expected final product URL, product body text, native screenshot and verified tab cleanup. Screenshots were reviewed by unique SHA-256 for product image, title, BRL price and absence of a blocking overlay. JSON OK counts matching data even when later page verification or rendering failed. One earlier T4 screenshot was a loading skeleton despite valid JSON and was excluded from full captures.

## Cost of completed work

| Instance / phones | Capture latency median, s | EC2 $/1,000 full captures | Proxy GB/full capture |
|---|---:|---:|---:|
| m7i.2xlarge / 4 | 92.5 | 5.17 | 0.0018 |
| m7i.2xlarge / 5 | 111.7 | 4.70 | 0.0315 |
| c7i.4xlarge / 7 | 104.2 | 8.98 | 0.1507 |
| m7i.4xlarge / 8 | 87.9 | 7.03 | 0.1329 |
| r7i.2xlarge / 5 | 104.1 | 6.35 | 0.0021 |
| g4dn.2xlarge / 5 | 122.9 | 16.28 | 0.4142 |
| g6.2xlarge / 5 | 111.0 | 20.75 | 0.0633 |

These rates include failed attempts and the deliberate homepage/dialog/settling waits. They exclude installation, boot, idle fleet time and setup retries. They are observed batch results, not maximum throughput or an SLA. Proxy traffic varied sharply with cache and profile history; it cannot be ranked as a hardware benefit. Multiply observed GB by the actual Evomi contract USD/GB rate to price proxy usage. That rate was not available, so the table does not invent a total scraping cost.

The extra disk/IP column assumes 200 GiB gp3 plus one public IPv4 address per node, adding about $0.0269/node/hour. It excludes proxy charges, Internet transfer, control-plane services, taxes and any reservation/Spot discounts. Disk and IP rates use [AWS EBS pricing](https://aws.amazon.com/ebs/pricing/) and [AWS VPC pricing](https://aws.amazon.com/vpc/pricing/).

## Capacity and production approach

During sampled windows where all product attempts overlapped, whole-host CPU averaged **3.97 vCPUs at four M7i phones**, **5.09 at five M7i phones**, and **6.06 at five L4 phones**. The final paired runs had maximum sample gaps below 1.3 seconds. These active-window values complement the draining-batch means above.

Successful M7i.2xlarge workflows averaged about 1.2 vCPU per phone during their active intervals in both four- and five-phone groups. These cgroup figures exclude the shared renderer. Phone anonymous-memory peaks ranged from about 2.1 to 2.8 GiB across the final groups, before file cache, shared services and host overhead. The CSV includes active-interval CPU averages; whole-host measurements remain the basis for admission.

- Use `TTT_RENDER_DEVICE=cpu`, fast fidelity and the tested 12 Hz compositor setting. A starting allocation is **about 2 vCPU per active phone at the node level**, with a **5–6 GiB working-memory budget per phone and at least 4 GiB left for the host/shared services**. Four phones fit this budget on 8 vCPU / 32 GiB. This is admission planning, not a tested hard cgroup limit.
- Ten active phones can start on **three M7i.2xlarge nodes**, with four slots per node and two spare slots, at roughly **$1.29/hour for EC2, the tested disks and IPv4 addresses**, before proxies and other services. Two nodes at five phones each cost about **$0.86/hour** on the same basis, but should be a denser canary configuration until soak-tested. Cross-node ten-phone execution was not measured in this run.
- Keep prepared workers warm. Downloading/extracting the runtime took minutes and is excluded from the active-page unit costs. Boot phones in stages, verify native Safari readiness and proxy country/health, and only then advertise their ready slots to the queue.
- Lease one phone per job. Keep phone data and proxy sessions independent. Drain a phone after ambiguous tab ownership, unverified cleanup or repeated session failures, preserving failure evidence. A proxy 410 is a failed upstream session and should remove that slot from service until its replacement is validated.
- Scale from queue demand and ready phone slots, with whole-host CPU/RAM monitoring plus per-phone counters. Include the shared renderer, which can live outside phone cgroups. Watch sustained CPU pressure and memory growth before increasing concurrency; these were short repeated bursts, not a multi-hour soak.
- Preserve strict egress and the existing proxy policy interface in a future orchestrator. Any new domain/IP blocking rules need separate capture tests because blocking required assets can produce incomplete pages. No unmeasured bandwidth savings are included here.

The R7i seven-phone stress case has a lower nominal $0.0756/slot/hour but only 6 full captures in 14 attempts and four native UI failures on the earlier revision. Its CPU p95 reached all eight vCPUs. It is not the recommended production capacity. C7i at seven phones approached the 32 GiB memory limit after repeated activity. M7i.4xlarge demonstrated eight active workflows with more RAM headroom, but the smaller M7i offers a useful granularity for admission and scaling.

Both GPU families were verified using the running phone's renderer selection and NVIDIA process/utilization evidence. At five phones T4 averaged about 7.5% GPU utilization with under 1 GiB VRAM, and final L4 averaged 10.8% with 1014 MiB peak VRAM. CPU p95 was near all eight vCPUs on both. More GPU memory was not the limiting resource in these trials. x86Sim's [Metal/Vulkan backend](https://github.com/x86sim/x86sim/blob/v0.22.1/docs/METAL.md) accelerates graphics while substantial browser and simulator work remains on the CPU. Larger GPU shapes were not tested because the available G-family quota was 8 vCPUs. L4 capacity also required a bounded retry in the selected availability zone.

## Product proof and changes shipped

The target was `https://shopee.com.br/product/1123264385/23998363467`. Successful responses matched shop `1123264385`, item `23998363467`, title `espelho penteadeira maquiagem bancada 60x50 base 50cm`, currency `BRL` and raw price `36500000` (R$365.00). Native screenshots displayed the product image, title, R$346.75 Pix price and R$365.00 alternative-payment price. These were captured from actual browser responses and native frames; no missing data was synthesized.

M7i.4xlarge has five successful product workflows overlapping for about 42.0 seconds in a run. CPU and GPU evidence includes independent phone manifests, native screenshots, DOM, raw response bodies with checksums, relay counters and one-second host/cgroup samples. Raw captures and credentials remain outside the repository. [Archive checksums](archive-checksums.json) identify the retained local evidence bundles.

The code changes are on `main` and the milestone branch `bench/cpu-gpu-20270101`:

- [9234760](https://github.com/felipdc/tungtungtungbrowser/commit/9234760) adds explicit CPU/auto/stable-GPU selection while preserving CPU as default.
- [2497ed5](https://github.com/felipdc/tungtungtungbrowser/commit/2497ed5) retries a transient read of native foreground state within a bound.
- [ae86aaa](https://github.com/felipdc/tungtungtungbrowser/commit/ae86aaa) adds a bounded native page-preparation callback, and [53e81a7](https://github.com/felipdc/tungtungtungbrowser/commit/53e81a7) preserves callback document-change failures.
- [a04eb6e](https://github.com/felipdc/tungtungtungbrowser/commit/a04eb6e) isolates default-renderer tests from explicit host GPU settings.
- [06d89db](https://github.com/felipdc/tungtungtungbrowser/commit/06d89db) permits one read-only snapshot retry after an explicit native busy reply and checks foreground identity again. It does not replay input.

All **197 unit tests** passed on the final CPU and GPU environments, and source CI passed for the final code revision. The initial CPU and T4 environments also passed the native browser fixture, including trusted native input, returned JSON, screenshot and owned-tab cleanup. Actual Shopee captures validate the final follow-up on both rendering modes.

## All measured groups

| Trials | Application / recipe | Full captures | CPU mean / p95 | Peak host GiB | EC2 $/phone/h |
|---|---|---:|---:|---:|---:|
| cpu6-r1 | 53e81a7 / 1 | 3/6 | 6.53 / 13.80 | 23.20 | 0.1190 |
| cpu7-r1, cpu7-r2 | 53e81a7 / 1 | 7/14 | 6.32 / 14.00 | 27.06 | 0.1020 |
| gpu3-r1, gpu3-r2, gpu3-r3 | 53e81a7 / 1 | 0/9 | 4.84 / 7.98 | 19.21 | 0.2507 |
| gpu5-r1, gpu5-r2 | 53e81a7 / 1 | 4/10 | 6.74 / 7.95 | 20.01 | 0.1504 |
| l43-r1, l43-r2 | 53e81a7 / 1 | 0/6 | 3.61 / 7.41 | 16.21 | 0.3259 |
| l45-r1, l45-r2 | 53e81a7 / 1 | 1/10 | 4.46 / 7.86 | 19.72 | 0.1955 |
| l4final5-r1, l4final5-r2 | 06d89db / 2 | 4/10 | 5.17 / 7.86 | 20.01 | 0.1955 |
| l4fix5-r1, l4fix5-r2 | 06d89db / 1 | 4/10 | 4.96 / 7.85 | 18.37 | 0.1955 |
| m7small3-r1, m7small3-r2 | 06d89db / 2 | 4/6 | 2.74 / 6.91 | 10.90 | 0.1344 |
| m7small4-r1, m7small4-r2 | 06d89db / 2 | 6/8 | 3.43 / 7.47 | 14.73 | 0.1008 |
| m7small5-r1, m7small5-r2 | 06d89db / 2 | 7/10 | 4.63 / 7.77 | 17.97 | 0.0806 |
| m7i3-r1, m7i3-r2 | 53e81a7 / 1 | 4/6 | 2.48 / 8.20 | 11.23 | 0.2688 |
| m7i8-r1, m7i8-r2 | 53e81a7 / 1 | 10/16 | 6.44 / 14.04 | 27.44 | 0.1008 |
| r7i3-r1, r7i3-r2 | 53e81a7 / 1 | 2/6 | 3.58 / 7.44 | 11.74 | 0.1764 |
| r7i5-r1, r7i5-r2 | 53e81a7 / 1 | 7/10 | 4.80 / 7.83 | 17.97 | 0.1058 |
| r7i7-r1, r7i7-r2 | 53e81a7 / 1 | 6/14 | 5.41 / 7.99 | 21.85 | 0.0756 |

The CSV retains unsuccessful GPU startup/low-concurrency groups. Early CPU diagnostics while the dialog recipe was still being developed are retained in the evidence archives and excluded from the comparison. An additional T4 CPU-renderer control used three phones, averaged 6.60 vCPUs and peaked at 11.22 GiB host RAM, with 1 full capture from 3 attempts and zero measured GPU utilization. Changing cache and page outcomes prevent a clean causal GPU speedup estimate from that single control.

## Reproduce the finalized recipe

Prepare an isolated Linux host using [setup](../../docs/setup.md), install the pinned runtime and create a `bench` pool. Start exactly the desired number of phones and configure a separate Brazilian proxy session for each using [proxy setup](../../docs/proxy.md). Stop other phones before each concurrency group. For GPU tests, set `TTT_RENDER_DEVICE=auto` before boot and verify the actual running renderer. The scripts below do not provision cloud resources or configure proxy credentials.

```sh
export TTT_BENCH_OUTPUT="$HOME/ttt-benchmark"
python benchmarks/aws-2027-01-01/run.py 5 trial-001
python benchmarks/aws-2027-01-01/run.py 5 trial-002
python benchmarks/aws-2027-01-01/analyze.py "$TTT_BENCH_OUTPUT"
```

Relay metrics are optional files named `proxy-bench-N.json` in the output root. Without those files the script cannot measure proxy bytes; do not interpret their absence as zero traffic. Raw `valid` in the runner means basic capture/data checks. The analyzer adds body-text qualification, and the reported full-capture totals additionally require screenshot review. Existing output run directories are rejected. Review the fixed target and timeouts in [run.py](run.py) before applying it to a different workload.

## Cleanup

All benchmark instances are terminated and no benchmark EBS volumes remain. The temporary security group, SSH key pair, termination schedules and scheduler IAM role/policy were removed. Cleanup was confirmed at `2027-01-01T15:50:28.559295+00:00`, within the authorized four-hour window. See [cleanup-summary.json](cleanup-summary.json).

## Detailed method and limits

Measured on 1 January 2027 in AWS us-east-2. Linux shared-tenancy On-Demand prices were retrieved from the AWS Price List API for US East (Ohio). All tests use the same application implementation, x86Sim 0.22.1, Mobile Runner 0.2.0 and iOS runtime 27.2 build 24B8117. The application fixes are on main. A later commit only isolates tests from the renderer environment variable.

Each simulator has independent persistent phone data, Safari cookies, an Inspector socket, a controller lease and a Brazilian Evomi proxy session. Country was checked through its assigned relay before use. The relay fails closed on an expired upstream session. Expired proxy sessions encountered during setup were renewed individually. CPU and GPU machines used different proxy sessions, so their Shopee acceptance rates are not a controlled experiment on hardware alone. Profiles and cookies survived instance resizes. Unknown tab state and native UI failures are retained as failures rather than silently retried.

Configuration was identical except renderer and EC2 hardware. Phones used fast fidelity, a 12 Hz compositor limit, four software-renderer threads, no idle freezing, Btrfs reflinks and a 4 GiB startup memory reserve. CPU rendering uses TTT_RENDER_DEVICE=cpu. GPU rendering uses TTT_RENDER_DEVICE=auto, with the running simulator's renderer record and NVIDIA process/utilization evidence checked to confirm the physical GPU. These results do not describe 60 fps streaming, normal-fidelity devices or ARM hosts.

Each attempted capture opens an owned Safari tab, visits the Shopee Brazil homepage, waits 15 seconds, dismisses cookie/language dialogs with native input, attempts a barrier before product navigation, then navigates to the same product. The destination uses a five-second settle window and native dialog handling. Dialog handling has a bounded 20-second observation loop even when no dialog appears. Product timeout is 90 seconds. Latencies and batch throughput include these intentional waits. The tests measure this capture recipe, not maximum navigation throughput.

The raw product response must be HTTP 200, have no API error, match the exact shop and item IDs, and include a nonempty title, a positive BRL price, the expected final product URL, a saved native screenshot and verified owned-tab cleanup. Final qualification additionally requires the product title and price in the saved DOM's body text outside script, style and head content. Qualified screenshots are reviewed by unique SHA-256 to confirm product image, title and price without a blocking overlay. A matching title embedded only in an application state script is insufficient. A valid JSON response followed by a verification redirect also fails full capture. Raw JSON success is reported separately. No challenge solving is used.

Resource sampling runs approximately every second through all concurrent attempts. CPU is busy Linux logical CPU time divided by elapsed wall time, reported in equivalent vCPUs. RAM is whole-host MemTotal minus MemAvailable, so it includes the OS and the shared renderer and excludes memory Linux estimates as reclaimable. Phone cgroup CPU, memory, anonymous memory and OOM counters are retained separately. The shared Metal/Vulkan renderer can live outside phone cgroups. Summing phone memory peaks would not reproduce whole-host working memory and is not used for capacity calculations. The CPU p95 column is the largest per-run p95 within a group; mean CPU is weighted by run duration.

Each reported concurrency is a tested number of simultaneously attempted workflows. It is not a promise that every phone successfully loads Shopee, nor a measured production SLA. Failures and waiting phones can consume less CPU than successful heavy pages. The safe production ratio therefore includes headroom. At least three successfully captured product workflows overlapped in the CPU evidence, with exact timestamps retained. Failed attempts remain in the cost-per-success denominator. First runs after starting additional phones can include cold application/translation work. Short repeated bursts do not replace a sustained production soak test.

Compute cost per allocated active slot is instance USD/hour divided by tested phone count. A second column adds 200 GiB gp3 at USD 0.08/GiB-month, using 730 hours/month, and one public IPv4 address at USD 0.005/hour. Cost per 1,000 full captures is the sum of measured batch wall times times the instance rate, divided by full captures, times 1,000. This excludes installation, boot, idle time and setup failures, which matter when provisioning short-lived workers. Proxy traffic is measured at the relay and includes traffic from failed attempts. The Evomi contract rate is unknown, so proxy cost remains measured GB times the actual USD/GB rate. Internet transfer, control-plane services, taxes, reserved pricing and Spot interruption costs are also excluded.

Sources: [EC2 On-Demand pricing](https://aws.amazon.com/ec2/pricing/on-demand/), [EBS pricing](https://aws.amazon.com/ebs/pricing/), [public IPv4 pricing](https://aws.amazon.com/vpc/pricing/), [M7i specifications](https://aws.amazon.com/ec2/instance-types/m7i/).

The initial matrix used application revision 53e81a7 (a04eb6e only isolates test environment settings). The final M7i.2xlarge and L4 trials used revision 06d89db, which retries a read-only native snapshot sequence once after a verified busy response. Their recipe version 2 also tolerates a dialog selector becoming hidden when the controller explicitly confirms no input was sent. The CSV separates application and recipe revisions. Earlier failures are retained; they are not combined with the finalized L4 group. A lab-only cleanup removed the abandoned Shopee tabs on L4 phone 1 before the final trials. This also changed its starting state, so the follow-up is not an isolated causal measurement of the code change.

Warmed and newly activated profiles transferred very different amounts of data. Do not infer that one CPU family lowers proxy costs from these observations. The original CPU matrix keeps profiles/cookies between resizes, and the GPU matrix uses a separate pool and separate proxies. The strongest finalized CPU/GPU comparison uses the same source revision, recipe and concurrency, but still has this proxy/session confounding. A randomized crossover with identical restored profiles and a larger URL sample is required before asserting a hardware-driven change in Shopee acceptance rates.

Each test is a draining batch: when a phone finishes, it is idle until the slowest attempt ends. Host CPU means therefore include those idle tails. Per-phone CPU averages are separately restricted to each workflow’s active interval; the CSV also reports a duration-weighted average for successful workflows. These cgroup CPU averages exclude the shared renderer and include the intentional browsing waits. A production queue that immediately refills finished slots can sustain higher utilization than a draining batch. This is another reason to start with four slots and soak-test the five-slot setting.
