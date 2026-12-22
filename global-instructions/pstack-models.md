# pstack model configuration
# defaults: 3

Provider-qualified per-role choices. Read the installed pstack provider-dispatch reference before dispatching a configured role. Every documented role remains present. `inherit-parent` and `auto` use the parent model natively and still count as one panel lane.

How to choose (the rows below are defaults that follow this policy; keep `pstack-models.cursor.mdc` on the same policy)
- Claude takes the interface with people and horizontal judgment that compares options broadly, such as judging and review. Codex takes vertical work that pushes a task forward or digs deep in an investigation. The parent that talks to people is Opus in Claude Code; Codex is mainly the worker, so the Claude Code judge is always a Codex model.
- A role that is hard and needs flexible thinking gets a strong model (astra) or opus or sol at a high effort. A role that carries out settled work gets opus (low to medium), sonnet (medium to high), or sol (low to medium).
- Fable is not used. Opus 5.6 scores above Fable 5.2 on benchmarks and costs less, so opus takes every Claude role. Revisit when a new Fable ships.
- Interrogate reviewers are a third-party check that assumes the design is right and only has to surface points of view, so medium effort is enough. Raise a lane to sol high or astra medium when the change looks risky.
- When only one effort can be chosen, use medium.
- Read each row's model as a family. Claude's `opus` and `sonnet` are aliases that always point at the latest version. For a Codex family (sol, astra), launch the newest version of that family in Codex's model list (`~/.codex/models_cache.json`) and report the substitution.

feature, refactoring: codex:gpt-6.2-sol@medium
bug-fix: codex:gpt-6.2-sol@high
perf-issue: codex:gpt-6.3-astra@medium
hillclimb: codex:gpt-6.2-sol@medium
judgment and prose: inherit-parent
arena runners: codex:gpt-6.3-astra@medium, claude:opus@high
arena cross-judge pool: claude:opus@high, codex:gpt-6.2-sol@high
swarm workers: codex:gpt-6.2-sol@medium
interrogate reviewers: claude:opus@medium, codex:gpt-6.2-sol@medium
codex writer sandbox: bounded
