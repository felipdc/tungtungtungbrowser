# Migrating from 0.1 (QEMU) to 0.2 (x86Sim)

Version 0.2 uses x86Sim with CPU rendering by default and optional Vulkan GPU rendering. QEMU launchers, VSOCK control,
Docker VM images, patched firmware helpers, VM cloning and QMP configuration are
removed from the default source tree. Git history retains the earlier backend.
There is no implicit fallback to QEMU.

Install the new runtime and create a fresh phone pool. Existing VM disk images,
cookies and profiles are not automatically converted. Back up old state before
removing a previous installation. The new catalog has an independent location.

Replace CID/port/VM-directory constructor options with `phone='ttt-1'` and,
optionally, `Runtime(directory=..., state=...)`. `BrowserProfile` version 2 stores
`backend: x86sim`, the phone name and runtime/state locations. Version 1 profiles
are rejected with a migration error. Recreate them intentionally.

`Browser` navigation, native input, screenshots and `InspectorSession` DOM,
Network, response-body, selector and owned-tab APIs remain. Native screenshots
are PNG; use `Screenshot.data` and `mime_type`, not an assumed JPEG encoding.
`Screenshot.jpeg` is retained only as a compatibility bytes accessor. Fast-mode
screen pixels are smaller than logical points; `coordinate_scale` can be below 1.

Install `.[pointer]` for selector clicks that analyze native highlight frames.
The old `inspector` extra and pymobiledevice3 are unnecessary: the Inspector
transport now uses Python's standard library and a per-phone Unix socket.

The native system proxy and strict cgroup egress rules replace the old VM proxy
containers. Recreate private upstream configuration using the proxy guide.
Do not copy deployment credentials or external-site captures into this repo.
