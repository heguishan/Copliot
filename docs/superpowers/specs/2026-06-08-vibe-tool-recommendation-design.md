# Vibe Tool Recommendation Design

## Goal

Add a separate Vibe Coding tool recommendation capability without changing the existing API planning flow.

## Scope

The feature rewrites a user query into execution steps, recommends an API call chain and tool order, prefers locally registered tools, and falls back to external skill sources for Codex, Claude Code, and related agent environments. The existing `/api_planning` endpoint and planning internals remain unchanged.

## Architecture

The implementation lives in a new `vibe_recommendation` package. It exposes a service layer that coordinates query rewriting, local tool lookup, external skill lookup, ranking, and installation command generation. Flask only adds a thin `/vibe_tool_recommendation` route that delegates to the service and returns a structured JSON response.

## Data Flow

1. Receive a user query and optional target agent list.
2. Rewrite the query into a normalized goal and ordered steps.
3. Search local tools first through the existing `ToolManager` interface.
4. If local tools match, return the local call chain and omit external recommendations.
5. If no local tools match, query external providers such as SkillsMP, skills.sh CLI search, and GitHub.
6. Return `call_chain`, `tool_order`, `install_commands`, `sources`, and a human-readable `message`.

## Compatibility

This feature is independent from the old planner. It does not change existing task status, tool invocation, Milvus indexing, or parameter extraction behavior. Future recommendation providers can be added by implementing the provider interface.

## Testing

Unit tests cover local-first behavior, external fallback command generation, and no-match messaging. Provider network calls are isolated behind interfaces so tests do not require live network access.
