# Choosing an engineering worker

Owner • Project maintainer · Last reviewed 2026-12-22 · [Project instructions](../AGENTS.md) · [Decisions](decisions.md) · [Resume point](active-work.md)

## Before dispatch

1. Call the promoted subagent MCP’s `list` tool. Confirm the running and served revisions match. Check provider name, model, locality, capabilities, setup, current status, available slots and cost. A server may have the correct revision yet cache an older provider list. Reconnect a stale or incomplete session through `~/Documents/Work/tools/agent-capabilities/bin/subagent-mcp` and check again.
2. Classify the inputs. Keep private evidence, reader queries, personal state, credentials and host settings out of remote prompts, tests, logs and worker trees. Split a mixed task into a synthetic implementation and a separate local check. Keep the [study data MCP](../README.md) disconnected from remote workers.
3. Discover the current linked checkouts with `git worktree list`. Choose an idle tree under `../knowgraph-wt/` for each independent task. The original `plan` and `review` trees contain staged design material. Use a clean tree for code-only assignments. In that tree inspect `git status --short --untracked-files=all`, `git ls-files` and `git diff --cached --stat`. Check untracked and ignored content before assigning a host worker. Protect existing edits.
4. Run `subagent doctor --provider NAME --no-probe --json` in the chosen tree. Check the workspace and binary, plus the OS boundary for a host worker or container setup for a contained worker. Pass an explicit provider, absolute workspace, `fallback="none"`, bounded task, allowed paths and independent verification command. Keep unrelated trees outside the task and use additional read denials when needed.

## Match the assignment to the provider

| Choice | Suitable work | Boundary |
| --- | --- | --- |
| Local oMLX | Bounded local reasoning, code checks and synthesis of approved project material | Keep private data on this Mac. Use host-side checks for the real archive, personal state or installed services. Do not copy those files into a linked tree. |
| BPPC | Narrow implementation and fixture tests | Its local driver label grants no access to private host data. Supply only code and synthetic examples. |
| Claude Max Sonnet 5.6 | Code, multi-step reasoning and independent review on an isolated synthetic task | Explicitly select `claude-sonnet`, model `claude-sonnet-5-6`. One concurrent worker. Model requests leave the Mac. Keep real study inputs and design snapshots out of scope. |
| DeepSeek | Bounded implementation and tests within the approved spending limit | Code and synthetic fixtures only. Check actual MCP spend and available budget before reusing this metered provider. A past charge grants no new budget. |
| Native Codex worker | Host integration, independent checks or recovery when the MCP lacks access, capability or capacity | Keep original privacy and cost limits. Use local commands and aggregate results for host-only evidence. No private material in delegation messages. |

For defense-sensitive changes involving authentication, permission boundaries, secrets, network access, execution or isolation, check for an authorized Unbound review first. Confirm the actual model before naming it in a review. If unavailable, record the gap and use an independent qualified reviewer where permitted. Leave mandatory gates in force.

## One-time pilot exception on 2026-12-22

For this [50-case calibration pilot](pilot-cases.md) alone, the owner authorized BPPC and Sonnet 5.6 on Claude Max to receive generated pilot questions and their public excerpts for review. Send only the necessary examples. Keep personal material, reader questions, previous votes, credentials, project snapshots and the rest of the archive out of the task. Preserve the sandbox, explicit provider selection and disabled fallback. This exception grants no paid API usage, automatic approvals or continuing permission for other datasets. The [blind owner review](pilot.md) remains local.

## Claude login and recovery

The named Claude provider uses the owner's existing subscription through the Claude Code login driver. It runs in a macOS host sandbox with a guarded workspace, explicit read denials and provider egress limited to `api.anthropic.com` and `claude.ai`. The driver places login material in a per-agent directory during a run. A refresh may rotate the owner's token. Preserve the sandbox and guard. Never pass credentials in prompts or manually copy them.

The 2026-12-22 registration used the promoted build `ebadfa24`. The host provider is outside the default and fallback chain. A fresh server listed it, and the no-probe doctor accepted the linked workspace. These checks establish setup only. Consult the [run log](log.md) for live evidence.

On failure, inspect the run ID, stop reason, changed files, verification output and costs. Release the slot after cleanup. Fix the brief, narrow the failing case or choose a qualified worker under the same data limits. Avoid automatic retries after budget, authentication or sandbox refusal. Keep verification independent from implementation. Integrate only reviewed outputs in main, repeat the checks there, then record the outcome and remaining risks in the project wiki.
