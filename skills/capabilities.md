# Capabilities

Skills name what they need done, not a runtime's tool. This table maps each capability to the tool that does it in each runtime. A skill's `rnfab` commands run the same everywhere, through the run-a-command capability.

| Capability | T3 Code | Claude Code | Codex | OpenCode |
|------------|---------|-------------|-------|----------|
| Run a command | The shell tool | `Bash` | The shell tool | The `shell` tool |
| Read and write Outline docs | The `outline` MCP tools | The `outline` MCP tools | The `outline` MCP tools, when the MCP server is configured | The `outline` MCP tools, when the MCP server is configured |
| List providers and models | `orchestrator_capabilities` | Not available: the session's own provider only | Not available: the session's own provider only | Not available: the session's own provider only |
| Start a child thread | `delegate_task`, with `target` naming the provider and model, or left out to inherit the thread's provider, model, and options, and `isolation: "worktree"` for its own worktree; never `t3_thread_launch`, which starts top-level threads | `Agent`, with `isolation: "worktree"` for its own worktree | `spawn_agent` | `subagent`, with the `general` agent; for its own worktree, `worktree_create` first, and the worktree's path in the brief |
| Wait for a child thread's result | The `delegate_task` result, following its `next` | The `Agent` result, or its task notification | `wait`, after `spawn_agent` | The `<background-result kind="subagent">` message, which arrives when the child finishes |
| Open a pull request | `pull_request_create` | `gh pr create`, through `Bash` | `gh pr create`, through the shell tool | `gh pr create`, through `shell` |
| Link a pull request guide | The guide link from `write_pull_request_guides` | The pull request link | The pull request link | The pull request link |
| Watch a pull request | `watch_pull_request`, which wakes the thread on a failed check, a review comment, and the merge | Not available: when the developer next writes, check once with `gh pr checks <PR url>`, `gh pr view <PR url> --json state,comments,reviews`, and, for inline review comments, `gh api --paginate repos/{owner}/{repo}/pulls/<number>/comments`, where gh fills in `{owner}` and `{repo}` from the current repo. Record the IDs of the comments handled in a task comment, so a later check skips them | Not available: when the developer next writes, check once with `gh pr checks <PR url>`, `gh pr view <PR url> --json state,comments,reviews`, and, for inline review comments, `gh api --paginate repos/{owner}/{repo}/pulls/<number>/comments`, where gh fills in `{owner}` and `{repo}` from the current repo. Record the IDs of the comments handled in a task comment, so a later check skips them | Not available: when the developer next writes, check once with `gh pr checks <PR url>`, `gh pr view <PR url> --json state,comments,reviews`, and, for inline review comments, `gh api --paginate repos/{owner}/{repo}/pulls/<number>/comments`, where gh fills in `{owner}` and `{repo}` from the current repo. Record the IDs of the comments handled in a task comment, so a later check skips them |
| Read a failed check's log | `ci_logs` | `gh run view <run id> --log-failed`, through `Bash` | `gh run view <run id> --log-failed`, through the shell tool | `gh run view <run id> --log-failed`, through `shell` |
| Load a skill | The skill tool | `Skill` | Reads `SKILL.md` from `.agents/skills` | `skill` |

## Where runtimes find files

* Claude Code reads skills from the plugin, and `CLAUDE.md`, which imports `AGENTS.md`.
* Codex reads skills from `.agents/skills` in the repo, `$HOME/.agents/skills`, and `/etc/codex/skills`. It reads `AGENTS.md`.
* OpenCode reads skills from `.opencode/skills`, `.claude/skills`, and `.agents/skills`, and the same folders under the home config. It reads `AGENTS.md`.
