# v1.0.0 verification

[PovForge v1.0.0](https://github.com/Chester-chs/CS2-povforge/releases/tag/v1.0.0)
was published on 2026-12-12 at 00:56:27 UTC. The release tag points to
`20f2b5da86a7394525f7283e457019ac61de85ba`. GitHub returned it as the latest
stable release.

## Windows checks

- [CI 48907462006](https://github.com/Chester-chs/CS2-povforge/actions/runs/48907462006)
  passed Ruff and the Windows suites on Python 3.11 and 3.12. Each suite passed
  900 tests with 67 skipped and all 53 director simulations.
- [Windows app 48907461954](https://github.com/Chester-chs/CS2-povforge/actions/runs/48907461954)
  passed 900 tests with 67 skipped and all 44 additional checks with the bundled
  FFmpeg. The packaged server and assistant reported 1.0.0 with 13 assistant tools.
  Installation, incremental update, reopening the native WebView2 window and
  uninstalling passed.

## Published files

The three downloads matched the SHA-256 digests reported by GitHub. Both packages
also matched the downloaded checksum list.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| PovForge-Setup.exe | 153834177 | `c18b7397c4219201f280bd5a684c78cb6c2bb3a9509445619434b3d8d31fd01a` |
| PovForge-windows.zip | 243509319 | `2e337bdc014614bce8dd7a6d2e41816e761412313b8d5579826fd6fbb54d2870` |
| SHA256SUMS.txt | 172 | `fdeb40d16e5a41cb64b4551e2dfb63442c3ff5a2b05e5c66c14871506abaf231` |

## Local verification

- The incremental updater used the verified release ZIP to upgrade 0.41.0. It
  replaced 32 files and removed none. All 11,088 installed files matched the
  release manifest by size and SHA-256. The reopened native window, Windows
  registration, both executables and the manifest reported 1.0.0. The installed
  icon matched the source asset.
- One match-order browser test failed during an additional local suite that was
  stopped before completion. Both match-order tests and the sidebar-order test
  passed together on a separate run.
- A test applying a mock release to a temporary directory also changed the
  installed application's Windows display version. After isolating the registry
  setting in pytest, all 24 update, path and project checks passed. The real
  display version was 1.0.0 before and after the run. The isolation applies to
  tests only and leaves the released application unchanged.
- A local Mirage demo produced a single continuous recording plan for 24 rounds.
  A full live recording in CS2 was not performed.
