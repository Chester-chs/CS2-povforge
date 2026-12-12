# v1.0.1 verification

[PovForge v1.0.1](https://github.com/Chester-chs/CS2-povforge/releases/tag/v1.0.1)
was published on 2026-12-12 at 01:51:13 UTC. GitHub marked it as the latest
stable release. Its tag points to `c6f6d141ad8dd2169d8a04701962ff16a578dc50`.

## Windows checks

- [CI 48913149924](https://github.com/Chester-chs/CS2-povforge/actions/runs/48913149924)
  passed Ruff and the Windows suites on Python 3.11 and 3.12. Each passed 918 tests
  with 67 skipped, followed by 53 director simulations.
- [Windows app 48913149869](https://github.com/Chester-chs/CS2-povforge/actions/runs/48913149869)
  passed 918 tests with 67 skipped and 44 additional checks using the bundled
  FFmpeg. The packaged app and the 13 assistant tools reported 1.0.1.
  Installation, incremental update, native WebView2 startup and uninstall passed.
- An earlier build was cancelled to include the Windows taskbar identity fix
  and wait for the new document's sidebar after reload. The first packaging run
  on the tagged commit failed one layout assertion at 1264 × 400. Both CI jobs
  passed that check. Four local runs covering both languages showed no text
  overlap or overflow in 320 measurements. The packaging rerun passed without
  changing the commit. The cause of the single failed measurement is unconfirmed.

## Downloads

All three downloads matched the SHA-256 digests reported by GitHub. Both
packages also matched the published checksum list.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| PovForge-Setup.exe | 156485340 | `8d593d6e3b0aacf2d1fa1ac931ed6184f698f81c2a476270e06aba9bb58a6fb6` |
| PovForge-windows.zip | 247375110 | `d5c8d849750c35287d8e93eb6bfccbc325ec12af72542077f9d21dbdf909fa62` |
| SHA256SUMS.txt | 172 | `6683341726103cd223cfd57f3ed1f142107bee136cf7bb174057aaf6dbc2c410` |

## Local Windows verification

- Incremental upgrade from 1.0.0 replaced 57 files and removed none. All 11,131
  installed files matched the release manifest. Windows registration, both
  executables and the running app reported 1.0.1.
- Windows reported one shell notification icon for the installed app. Sending
  the title bar's close command hid the window. After 12 seconds its local
  server still responded. Launching the app again restored the original process
  and window handle. Independent WinForms probes covered double-click, exit,
  status text, opening the selected output directory with a substitute opener,
  shutdown for updates, and closing with the preference disabled.
- The old red P could remain on the taskbar even when the executable and
  window icon already contained the new artwork. A stable application ID fixed
  window grouping. The released build omitted the dynamic win32timezone import
  used when migrating old shell links. The local installation's two standard
  shortcuts were migrated separately with a fresh path to the same ICO. A
  cold restart confirmed the orange taskbar icon and the enabled tray setting.
- The follow-up packaging change includes the missing import and a distinct
  shortcut icon path. The published binaries and checksums above are unchanged.
