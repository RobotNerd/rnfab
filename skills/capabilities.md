# Capabilities

Skills name what they need done, not a runtime's tool. This table maps each capability to the tool that does it in each runtime. A skill's `rnfab` commands run the same everywhere, through the run-a-command capability.

| Capability | T3 Code | Claude Code | Codex | OpenCode |
|------------|---------|-------------|-------|----------|
| Run a command | The shell tool | `Bash` | The shell tool | The `shell` tool |
| Read and write Outline docs | The `outline` MCP tools | The `outline` MCP tools | The `outline` MCP tools, when the MCP server is configured | The `outline` MCP tools, when the MCP server is configured |
| List providers and models | `orchestrator_capabilities`, with `search` for a model its short list omits | Not available: the session's own provider only | `list_agent_models`, for the session's own provider only | The `models` tool, for the providers it has configured |
| Start a child thread | `delegate_task`, with `target` naming the provider and model, or left out to inherit the thread's provider, model, and options, and `isolation: "worktree"` for its own worktree; never `t3_thread_launch`, which starts top-level threads | `Agent`, with `isolation: "worktree"` for its own worktree | `spawn_agent`. For a separate checkout, follow [Codex worktrees](#codex-worktrees) first. | `subagent`, with the `general` agent; for its own worktree, `worktree_create` first, and the worktree's path in the brief |
| Wait for a child thread's result | The `delegate_task` result, following its `next` | The `Agent` result, or its task notification | `wait_agent` for an update. Read the child’s final message for its result. A timeout leaves the child running. | The `<background-result kind="subagent">` message, which arrives when the child finishes |
| Open a pull request | `pull_request_create` | `gh pr create`, through `Bash` | `gh pr create`, through the shell tool | `gh pr create`, through `shell` |
| Link a pull request guide | The guide link from `write_pull_request_guides` | The pull request link | The pull request link | The pull request link |
| Watch a pull request | `watch_pull_request`, which wakes the thread on a failed check, a review comment, and the merge | Not available: when the developer next writes, check once with `gh pr checks <PR url>`, `gh pr view <PR url> --json state,comments,reviews`, and, for inline review comments, `gh api --paginate repos/{owner}/{repo}/pulls/<number>/comments`, where gh fills in `{owner}` and `{repo}` from the current repo. Record the IDs of the comments handled in a task comment, so a later check skips them | Not available: when the developer next writes, check once with `gh pr checks <PR url>`, `gh pr view <PR url> --json state,comments,reviews`, and, for inline review comments, `gh api --paginate repos/{owner}/{repo}/pulls/<number>/comments`, where gh fills in `{owner}` and `{repo}` from the current repo. Record the IDs of the comments handled in a task comment, so a later check skips them | Not available: when the developer next writes, check once with `gh pr checks <PR url>`, `gh pr view <PR url> --json state,comments,reviews`, and, for inline review comments, `gh api --paginate repos/{owner}/{repo}/pulls/<number>/comments`, where gh fills in `{owner}` and `{repo}` from the current repo. Record the IDs of the comments handled in a task comment, so a later check skips them |
| Read a failed check's log | `ci_logs` | `gh run view <run id> --log-failed`, through `Bash` | `gh run view <run id> --log-failed`, through the shell tool | `gh run view <run id> --log-failed`, through `shell` |
| Load a skill | The skill tool | `Skill` | Reads `SKILL.md` from `.agents/skills` | `skill` |

## Codex worktrees

In native Codex, children share the parent’s checkout by default. When a task needs its own worktree, choose a fresh branch and an unused absolute path in a writable directory outside the batch checkout. Run this once per task before starting its child:

```bash
git worktree add -b "<coder-branch>" "<path>" "<batch-branch>"
```

On success Git reports the checked-out commit. If creation fails, report the blocker and leave the child unstarted.

Give the child the absolute path and branch in its brief. Have it verify its working directory and branch before editing, use that directory for every command, and use absolute paths there for file edits. Merge from the batch checkout. After the merge, remove only the clean worktree created for that task with `git worktree remove "<path>"`. Keep it on failure for recovery.

## Starting a child on another model

The roles in `skills/work/roles.md` need a child on a chosen model. What happens when a runtime can't start one is in `roles.md`.

* **Claude Code:** the `Agent` tool's `model`: `sonnet`, `opus`, `haiku`, or `fable`, so a Claude model only. Omitted, the child takes the agent definition's model, then the configured default subagent model, then the session's, so leaving it out doesn't guarantee the session's model: to use it, name it.
* **Codex:** `spawn_agent`'s `model`, one `list_agent_models` lists, so a Codex model only. It needs `fork_turns: "none"`, and the tool says to set a model only when the user asks. Omitted, or with `fork_turns` omitted or `"all"`, the child inherits the session's model and takes no override.
* **OpenCode:** the `subagent` tool's `model`, as `provider/model`, a chat model the `models` tool lists. The tool says to set it only when the user asks. Omitted, the child uses the chosen agent's configured model, then the session's.
* **T3 Code:** `delegate_task`'s `target`, with the `providerInstanceId` and `model` that `orchestrator_capabilities` lists, so any listed provider. Omitted, it inherits the thread's.

## Where runtimes find files

* Claude Code reads skills from the plugin, and `CLAUDE.md`, which imports `AGENTS.md`.
* Codex reads skills from `.agents/skills` in the repo, `$HOME/.agents/skills`, and `/etc/codex/skills`. It reads `AGENTS.md`.
* OpenCode reads skills from `.opencode/skills`, `.claude/skills`, and `.agents/skills`, and the same folders under the home config. It reads `AGENTS.md`.
