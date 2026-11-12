# Dessert Control Room Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace the v0.1.58 office dashboard with a dessert-style, data-bound Windows control panel and create a separate v0.1.59 release.

**Architecture:** Keep Tkinter and existing controller snapshots. Rebuild only `red_theme.py`, update UI smoke assumptions and version metadata, and package with the established offline PyInstaller toolchain. Add one generated decorative asset without text or controls.

**Tech Stack:** Python 3.12, Tkinter/ttk, Pillow, PyInstaller.

**Spec:** `docs/superpowers/specs/2026-11-10-dessert-control-room-design.md`

## Global Constraints

- Preserve `ninja_flow.py` and `multi_controller.py` operation and scheduling logic.
- Do not add dependencies or fake statistics.
- Preserve the v0.1.58 release; create v0.1.59 as a separate artifact.
- Retain native title bar, resizing, DPI support, F8 pause/resume, ESC stop, logs, and log folder access.
- Do not send real game input during verification.

## Review Focus

- No-controller startup and absent metrics display em dashes, never fabricated numbers.
- Four browser rows remain readable at minimum window size.
- Paused/stopping/error states remain distinct and reflect real snapshots.
- Start/stop/pause controls retain their original callbacks and disabled rules.
- Decorative image scaling does not cover widgets or cause layout overflow.

---

### Task 1: Rebuild dessert control-room layout

**Files:** Modify `app/red_theme.py`; add `app/assets/dessert-frame.png`.

- [x] Replace office navigation and scene with a responsive pink dessert two-column layout.
- [x] Bind status, elapsed time, totals, browser counters and metrics to existing app vars/snapshots.
- [x] Keep start/stop/pause callbacks, log expansion and open-log-folder action intact.
- [x] Use a non-interactive decorative background image only; keep all functional UI as Tk widgets.

### Task 2: Update app version and UI smoke contract

**Files:** Modify `app/share_app.py`.

- [x] Set app title/version to 0.1.59.
- [x] Update `--ui-smoke` checks to assert dessert layout and resize reflow without starting a controller or sending input.

### Task 3: Create a separate v0.1.59 package

**Files:** Create `.share-build/scripts/build_studio_059.py`; modify `README.md`, `app/README.zh-TW.md`.

- [x] Copy the established builder and update version and asset manifest only.
- [x] Build into new v0.1.59 folder and ZIP; refuse overwrite.
- [x] Update release links and version descriptions.

### Task 4: Verify release

**Files:** No source changes expected.

- [x] Run syntax/UI smoke and packaged offline self-test/UI smoke.
- [x] Check ZIP CRC, file list, SHA256, asset inclusion, and source hashes.
- [x] Confirm protected operation files have no diff from task baseline and no game inputs were sent.
