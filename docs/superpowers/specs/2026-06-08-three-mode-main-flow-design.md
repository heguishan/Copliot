# Three Mode Main Flow Design

## Goal

Expose three visible user modes in the main question flow:

1. Simple mode for lightweight questions without external skill marketplace lookup.
2. Planning execution mode for prompt rewriting, intent recognition, plan generation, local tool resolution, and external fallback install commands.
3. Vibe Coding mode for recommending Codex, Claude Code, and related agent skills with install commands.

## User Flow

The front end shows a segmented control with three choices:

- `简单问题`
- `规划执行`
- `Vibe Coding`

All three modes submit through `/api_planning` with a `mode` field. The old `isCopilot` flag remains for compatibility but no longer carries the full routing meaning by itself.

## Backend Flow

`/api_planning` creates a task as before. The background task resolves the mode:

- `simple`: run the existing lightweight chat path. It does not query skills.sh, SkillsMP, or GitHub.
- `planning`: run the new planner preflight first. The preflight rewrites the query, classifies intent, produces a plan, resolves tools locally first, and only queries external sources if local tools are missing. If local tools exist, it can continue into the existing `ApiPlanningHub` execution path.
- `vibe_coding`: call `VibeToolRecommendationService` and return install commands for target agents.

## Isolation

The new orchestration code lives in `vibe_recommendation`. Flask only delegates to it. Existing API planning classes remain unchanged and can still be used by planning mode after the new preflight.

## Output Shape

Planning and Vibe Coding modes return a structured JSON string in `systemOutput` so the current front end can display it without graph-specific changes. The object includes:

- `mode`
- `rewritten_query`
- `intent`
- `plan`
- `tool_order`
- `install_commands`
- `message`

## Success Criteria

- The front end exposes exactly three mode buttons.
- `simple` mode does not call external skill providers.
- `planning` mode returns visible plan and tool list before or instead of execution.
- `vibe_coding` mode returns Codex/Claude Code install commands.
- Existing ordinary task polling still works.
