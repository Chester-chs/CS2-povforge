# v0.41.0 verification

[v0.41.0](https://github.com/Chester-chs/CS2-povforge/releases/tag/v0.41.0) was published
2026-12-11T22:33:11Z from `98a51f5b0b2eea0e0add78753cdd281fabe13680`. The tag points
to this commit and the release was marked latest.

## Windows checks

- [CI 48888039256](https://github.com/Chester-chs/CS2-povforge/actions/runs/48888039256)
  passed Ruff, the director script and the Windows suites on Python 3.11 and 3.12.
  Each suite passed 861 tests and skipped 66.
- [Windows app 48888234395](https://github.com/Chester-chs/CS2-povforge/actions/runs/48888234395)
  passed 861 tests with 66 skipped, then passed all 44 editing, sample and multi-match
  checks with the packaged FFmpeg. The assistant smoke check reported 13 tools and version
  0.41.0. The installer created both shortcuts. The incremental update, native WebView2
  window and uninstall checks passed.
- The first CI run on `09cf1b6` failed four control tests waiting for the WebGL probe or
  the first lens. Emulating reduced motion reproduced the missing probe locally. The
  tests now specify all three accessibility preferences for each graphics scenario
  and toggle reduced motion, reduced transparency and forced colours individually.
  Production continues to respect the system preferences.

## Published assets

| File | Bytes | SHA-256 reported by GitHub |
| --- | ---: | --- |
| PovForge-Setup.exe | 153348797 | `3104e77415041f1ee7b5893aa0875d0ee019974eb062da1ff8da0e686cbb4eb5` |
| PovForge-windows.zip | 243075607 | `e10ce2f71d03f6cbf777376e6fe929dcb75f2ffd25d27144ffc718fd6ec62b9d` |
| SHA256SUMS.txt | 172 | `28e03c1198c7649cb4051a9936098ad50d4875af78b18d183d1a5b1b1b288117` |

## Local checks

- The final full suite passed 926 tests. One lyric editor browser test timed out waiting
  for the initial demo list. A previous run saw the same startup timeout in the library
  player test. A separate run of both files together with the frame and liquid controls
  tests passed all 11 tests. The earlier failed cases also passed on recheck. Local Ruff,
  JavaScript syntax checks and the director simulation passed. The wheel and PyInstaller
  data collection included the new assets and MIT licence.
- The installer and ZIP both matched their published digests. The in-place installer
  could not replace a running CLI executable and stopped after removing part of the
  previous runtime. The verified release ZIP restored missing files. The incremental
  updater replaced both executables without stopping the existing CLI sessions.
  All 11,088 files matched the release manifest by size and SHA-256. The reopened desktop
  window and the registered application both reported 0.41.0.
- A separate native WebView2 window served the installed frontend with a temporary
  profile and fixture data. At 1264 × 811 and 100% scale the native scrollbar was 15 px
  wide. Clearances to its inner edge were 8 px for the recording bar, 20 px for the
  lens and 24 px for the button. In both themes a pointer drag beside the button moved
  the scrollbar from 1122 to 893 and back to 1122. The browser regression previously
  measured a 9 px overlap with a 17 px scrollbar. It now checks 100%, 125% and 150%
  device scales and scrollbar widths of 12, 17 and 22 px, including long labels.
- On a GeForce RTX 5070 Ti Laptop GPU, three short WebView2 frame callback samples
  averaged 4.17 ms for toggles, 4.24 ms for scrolling and 4.17 ms for the appearance
  slider. Each had a 4.3 ms 95th percentile. These measure UI callback timing on this
  machine. Low-end hardware was not benchmarked. Software rendering and missing WebGL2
  were simulated. No CS2 or HLAE session was launched.
