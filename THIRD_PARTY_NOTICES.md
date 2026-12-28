# Third-party components

This repository's Python controller is MIT licensed. Runtime dependencies are
installed separately; their licenses are not changed by this repository.

| Component | Pinned version / source | License / distribution |
| --- | --- | --- |
| x86Sim | 0.22.1, https://github.com/x86sim/x86sim/tree/v0.22.1 | GPL-3.0; consult upstream LICENSE and corresponding source |
| Mobile Runner | 0.2.0, source revision `4fe476a1aa367b2d00bc32287276211f8eb23509`, https://github.com/nassim-arifette/mobile-runner | MIT OR Apache-2.0; upstream license files apply |
| Pillow (optional pointer analysis) | Python dependency `Pillow>=10`, https://github.com/python-pillow/Pillow | MIT-CMU and bundled-library notices |
| Apple simulator runtime | build 24B8117, downloaded separately by Mobile Runner | Proprietary Apple terms; not included in this source repository |

`runtime.lock.json` records exact release URLs and SHA-256 digests. The installer
downloads upstream artifacts without patching them. x86Sim's AppImage includes
additional components; consult its bundled notices and corresponding source
before redistributing a binary image. A source-only checkout is not a binary
redistribution package. Review dependency licenses before publishing containers,
AMIs or other bundles containing downloaded runtime software.

The former QEMU backend and its component notices remain in Git history. Version
0.2 does not ship those sources or depend on that VM backend.
