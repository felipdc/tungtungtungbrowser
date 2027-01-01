# Linux setup

Tested baseline: Ubuntu 24.04, x86-64, systemd user manager. ARM hosts and macOS
cannot run this backend. No KVM, QEMU, GPU or firmware patching is needed.

```sh
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip curl unzip squashfs-tools \
  libvulkan1 mesa-vulkan-drivers libegl1 libgles2 libx11-6 libxcb1 \
  libxkbcommon0 libwayland-client0 libasound2t64 libpulse0 libnss3 \
  btrfs-progs iptables
sudo loginctl enable-linger "$USER"
```

x86Sim uses unprivileged user namespaces. Ubuntu's AppArmor user-namespace
restriction may need a dedicated policy or, on a dedicated disposable lab host,
`sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`. Do not change a
shared host's security policy without reviewing its other workloads. The
runtime needs `/run/user/UID/bus` from the systemd user manager.

Install the Python package and pinned runtime using the README. Defaults:

| Content | Location |
| --- | --- |
| Executables | `~/.cache/tungtungtungbrowser/x86sim` |
| Catalog, Apple runtimes and per-phone data | `~/.local/state/tungtungtungbrowser/catalog` |
| Translation cache and controller leases | `~/.local/state/tungtungtungbrowser` |

Override with `TTT_RUNTIME_DIR` / `TTT_STATE_DIR`, or CLI `--runtime-dir` /
`--state-dir`. Use a dedicated catalog for this controller. Do not concurrently
control its phones from Mobile Runner or another tool: external tools do not
participate in the controller's ownership locks.

Phone pools clone a prepared device. Put state on Btrfs (or another filesystem
with supported reflinks). For a fresh dedicated host, mount a separately
provisioned Btrfs volume at the chosen state location before fetching the runtime.
Do not format an existing volume with data on it. Reserve substantial disk
headroom: downloads, extraction and copy-on-write phone activity all need space.

`runtime.lock.json` pins upstream artifacts, runtime build, default renderer and
source revisions. The installer verifies archive digests before extraction and
refuses an unrecognized existing installation. Runtime fetching is separate
because it downloads Apple software. Re-run it explicitly after an interrupted
download. Source installation does not start phones automatically.

Stop every phone with `phone stop` when finished. Persistent cookies and phone
data remain in the catalog for later starts. Terminating a cloud instance does
not remove separately retained disks; manage those explicitly in deployment.

After boot, run the local native integration check (requires `.[pointer]`):

```sh
python scripts/check_native_browser.py --phone ttt-1 --output /tmp/native-check-001
```

It serves a local fixture, opens an owned Safari tab, uses a native selector click,
checks the resulting JSON response and trusted input record, saves a native PNG,
and verifies tab cleanup. It performs no external-site requests. Keep the output
outside the checkout. A failure retains its evidence and returns a nonzero status.
