# Fixtures

Real `claude -p --output-format json` results recorded with Claude Code 2.1.337 on 2026-12-10, model `haiku`.
Session ids, uuids, tool-use ids and local paths are replaced with placeholders; nothing else is edited.

| File | How it was produced |
|---|---|
| `success.json` | `claude -p "Reply with exactly: ok"` |
| `denied.json` | `--permission-mode dontAsk --setting-sources project`, prompt asks to create a file. Exit 0, `subtype: success`, `is_error: false`, yet both tool calls were denied |
| `max_turns.json` | `--max-turns 1` with a prompt that needs two tool calls |
| `not_logged_in.json` | `CLAUDE_CONFIG_DIR` pointing at an empty directory. Exit 1, `subtype: success`, `is_error: true` |
| `budget.json` | `--max-budget-usd 0.0001` |
