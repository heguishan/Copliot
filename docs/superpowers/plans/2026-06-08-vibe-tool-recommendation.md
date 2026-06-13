# Vibe Tool Recommendation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an isolated Vibe Coding tool recommendation API that rewrites user requests, prefers local tools, and falls back to external skill marketplaces.

**Architecture:** A new `vibe_recommendation` package owns all recommendation logic. `app.py` only wires one route to the service and keeps the existing API planning flow unchanged.

**Tech Stack:** Python 3.11, Flask, unittest, requests, existing ToolManager.

---

### Task 1: Service Contract

**Files:**
- Create: `tests/test_vibe_recommendation.py`
- Create: `vibe_recommendation/models.py`
- Create: `vibe_recommendation/service.py`

- [x] Write failing tests for local-first behavior, external fallback install commands, and no-match messaging.
- [x] Run `.\.venv\Scripts\python.exe -m unittest tests.test_vibe_recommendation -v` and verify failure because the module does not exist.
- [ ] Implement dataclasses and service orchestration.
- [ ] Re-run the focused tests and verify they pass.

### Task 2: Provider Implementations

**Files:**
- Create: `vibe_recommendation/query_rewriter.py`
- Create: `vibe_recommendation/local_tool_provider.py`
- Create: `vibe_recommendation/external_skill_providers.py`

- [ ] Implement heuristic query rewriting.
- [ ] Implement local ToolManager provider.
- [ ] Implement SkillsMP, skills.sh page, and GitHub provider fallbacks with short timeouts.
- [ ] Keep provider errors non-fatal.

### Task 3: Flask Integration

**Files:**
- Modify: `app.py`
- Modify: `utils/const.py`

- [ ] Add `/vibe_tool_recommendation`.
- [ ] Add default permission for the new endpoint.
- [ ] Return `call_chain`, `tool_order`, `install_commands`, `sources`, and `message`.
- [ ] Run import and unit-test verification.
