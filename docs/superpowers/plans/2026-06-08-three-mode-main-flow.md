# Three Mode Main Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire simple, planning execution, and Vibe Coding modes into the main question flow.

**Architecture:** Add a focused mode router and planning orchestrator under `vibe_recommendation`. Keep Flask as a thin adapter and preserve the existing `ApiPlanningHub` path for executable local-tool planning.

**Tech Stack:** Python 3.11, Flask, vanilla JavaScript, unittest.

---

### Task 1: Mode Router

**Files:**
- Create: `tests/test_vibe_modes.py`
- Create: `vibe_recommendation/mode_router.py`

- [x] Write failing tests for simple, planning, and Vibe Coding routing.
- [ ] Implement mode normalization and routing.
- [ ] Run `.\.venv\Scripts\python.exe -m unittest tests.test_vibe_modes -v`.

### Task 2: Planning Orchestrator

**Files:**
- Create: `vibe_recommendation/orchestrator.py`

- [ ] Generate rewritten query, intent, plan steps, local tool order, external fallback, and install commands.
- [ ] Keep provider failures non-fatal.
- [ ] Add test coverage through `tests/test_vibe_modes.py`.

### Task 3: Flask Main Flow Integration

**Files:**
- Modify: `app.py`

- [ ] Accept `mode` in `/api_planning`.
- [ ] Dispatch `simple`, `planning`, and `vibe_coding`.
- [ ] For planning mode, show orchestration output and continue old execution only when local tools are present.

### Task 4: Frontend Three Mode Control

**Files:**
- Modify: `static/index.html`
- Modify: `static/app.js`

- [ ] Replace the two-mode segmented control with three buttons.
- [ ] Send `mode` with every task request.
- [ ] Keep task polling unchanged.

### Task 5: Verification

**Files:**
- Compile: `app.py`, `vibe_recommendation`, `tests`

- [ ] Run mode tests and existing recommendation/chat helper tests.
- [ ] Run `compileall`.
- [ ] Report exact verification output.
