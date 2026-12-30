# disk-recovery-tool: rules for agents

Recovery tool for a damaged 8 TB exFAT disk (scrambled sectors). Read `README.md` (build, the three stages,
current status) and `../plans/archive/disk-recovery-tool-plan.md` (phases and their exit criteria) before changing anything.

Rules for every project: the root `AGENTS.md` one folder up (cloud sessions: `AGENTS.md` in the mbm-plans repo). Plan and status: `../plans/projects/disk-recovery-tool.md`.

## Safety first (from the plan)
- **Never write to the damaged source disk.** Every tool opens the source read-only; keep it that way.
- Never touch a real disk yourself (`\\.\PhysicalDriveN`): real-disk access, destructive operations and anything
  that can overwrite existing recovery data (images, rescue maps, recovered folders) need the owner's explicit OK.
  Work on synthetic images in `tests/`.
- Never report a file as complete when any of its source ranges is unreadable (`complete` / `partial` /
  `unreadable` / `metadata-damaged` must stay truthful).
- Rescue-map checkpoints stay atomic, with a last-known-good backup; image data is flushed before its range is
  marked rescued.
- The stages run in order: 1 imaging, 2 exFAT parser (original names), 3 carving only for what stage 2 missed.

## Layout
- C++ (CMake, MinGW via scoop): `imager/`, `exfat-parser/`, `carver/`, `map-tool/`, shared code in `common/`.
- `recovery_gui.py`: Tkinter front-end that always shows the exact command it runs. `recover.ps1`: guided menu.
- `index.html`, `robots.txt`, `sitemap.xml`, `assets/`: landing page, English only (root rule for non-app sites).

## Build and test
```bash
export PATH="/c/Users/mbehd/scoop/apps/mingw/current/bin:$PATH"
cmake -S . -B build -G "MinGW Makefiles" && cmake --build build
ctest --test-dir build --output-on-failure
```
Every change to a tool needs a test in `tests/` (C++ unit tests or the `*_integration.ps1` scripts on synthetic images).

## CI and deploy (public repo, GitHub-hosted runners are fine)
- `release.yml` (Windows only): builds the engine, runs ctest, packages GUI + `engine\` + `manifest.json` +
  `SHA256SUMS.txt` as `DiskRecoveryTool-windows.zip`, and publishes a release only when `VERSION` in
  `recovery_gui.py` has no `v<VERSION>` tag yet. Bump `VERSION` to release; macOS/Linux are not packaged.
- Imager exit codes are part of the GUI contract (3 low space, 4 unresponsive, 5 stop requested via
  `<dest>.stop`, 6 refused existing image/map/report, 7 refused resume of another source (fingerprint or
  rescued-sample mismatch; `--allow-new-source-id` only skips the fingerprint), 8 refused destination on the source
  disk, 9 busy: another run holds `<dest>.lock`; carver/parser also return 9 on a held `<output>\.recovery.lock`).
  The test build fakes disk numbers with `IMAGER_TEST_SOURCE_DISK` / `IMAGER_TEST_DEST_DISK` and injects faults with
  `IMAGER_TEST_FAIL_WRITE_AFTER` / `IMAGER_TEST_CHECKPOINT_BYTES` (never compiled into the release imager); `IMAGER_TEST_STOP_IN_VERIFY=resume|finalize` asks for a stop while parts are
  hashed. Opening an `.rci` and finalizing hash every part: keep the progress and the cancel, never skip the check. The map is
  saved right after the destination opens; keep it that way (a crash before the first checkpoint must stay resumable).
  `tests/fuzz_tests.cpp` (fixed seed) covers map and `.rci` loading; extend it when a loader changes. GUI texts live in `gui_i18n.py` (EN/SV/FA; HI/ZH/AR in `gui_i18n_ai.py` from `scripts/translate_texts.py` through mbm-ai, rerun after adding English text; keys checked
  by `tests/gui_contract_test.py`); command lines come only from the `build_*_args` functions.
- The GUI never waits on the Tk thread and never kills a tool without asking (`tests/gui_job_test.py`); a packaged GUI
  only starts an engine whose SHA-256 is in `manifest.json` (`check_engine`). In `release.yml` only the `publish` job
  may write, and actions stay pinned to full commits.
- `deploy-vps.yml`: copies the landing page to the VPS `static-sites` container
  (`disk-recovery-tool.mbm-group.se`). A push runs the checks; the deploy waits for the owner's 🚀 in MBM Control.
  Never start a deploy yourself.
- Docs and comments in English. Git author: Mohammad Behdad Moudi <mbehdadm@gmail.com> (root rule).

## More detail (read the file when your task touches it)
