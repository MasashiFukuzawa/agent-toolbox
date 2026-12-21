# pstack model configuration
# defaults: 3

Provider-qualified per-role choices. Read the installed pstack provider-dispatch reference before dispatching a configured role. Every documented role remains present. `inherit-parent` and `auto` use the parent model natively and still count as one panel lane.

選び方（下の各行はこの考え方による既定値。Cursor用の `pstack-models.cursor.mdc` と同じ考え方で揃える）
- 人との窓口と、広く見比べる水平の判断（審判・レビュー）はClaudeに任せる。作業を進める、調べて深掘りするといった垂直の仕事はCodexに任せる。
- 難しく発想の柔軟さが要る役は、賢いモデル（fable、astra）か、opus・solの高いeffortにする。決まったことを実行する役は、opus（low〜medium）、sonnet（medium〜high）、sol（low〜medium）、terra（medium〜high）にする。
- effortを1つに絞る時はmediumにする。
- 各行のモデルは系統の指定として読む。Claudeの `fable`・`opus`・`sonnet` は別名で、常に最新の版を指す。Codexの系統（sol、astra、terra）は、Codexの使えるモデルの一覧（`~/.codex/models_cache.json`）に同じ系統の新しい版があればそれで起動し、読み替えたことを報告する。

feature, refactoring: codex:gpt-6.2-sol@medium
bug-fix: codex:gpt-6.2-sol@high
perf-issue: codex:gpt-6.3-astra@medium
hillclimb: codex:gpt-6.2-sol@medium
judgment and prose: inherit-parent
arena runners: codex:gpt-6.3-astra@medium, claude:fable@medium
arena cross-judge pool: claude:fable@medium, codex:gpt-6.3-astra@medium
swarm workers: codex:gpt-6.2-sol@medium
interrogate reviewers: claude:fable@medium, codex:gpt-6.3-astra@medium
codex writer sandbox: bounded
