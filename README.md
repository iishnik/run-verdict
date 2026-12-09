# runverdict

Say what a headless `claude -p` run really did.

A scheduled `claude -p` job can exit `0`, print `"subtype": "success"` and `"is_error": false`, and still have done nothing: every tool call was denied by the permission mode. A job that is not logged in prints `"subtype": "success"` too, next to `"is_error": true`. A cron line that checks only the exit code reports green for both.

`runverdict` reads the result object and gives one verdict with its own exit code. Python 3.9+, standard library only, one small module.

```text
$ runverdict run --timeout 600 --ledger runs.jsonl --name nightly -- \
    claude -p "Create a file named x.txt containing hello" \
    --output-format json --permission-mode dontAsk --max-turns 5
runverdict: DENIED (exit 10): 1 tool call(s) were denied (Write); the run looks successful but may be incomplete
```

A recorded run of the same kind, as the CLI itself reports it (Claude Code 2.1.337): process exit `0`, `subtype: "success"`, `is_error: false`, and `permission_denials` holding two refused calls. [`tests/fixtures`](tests/fixtures) has the recorded results.

## Verdicts

| Status | Exit | Means |
|---|---|---|
| `ok` | 0 | finished, nothing denied, non-empty result |
| `denied` | 10 | the run finished, but tool calls were denied (`permission_denials` is not empty): the work may be incomplete, check what was refused |
| `auth` | 11 | not logged in, or no credential (the CLI reports `subtype: success` here) |
| `max_turns` | 12 | stopped at `--max-turns` |
| `budget` | 13 | stopped at `--max-budget-usd` |
| `api_error` | 14 | the API call failed |
| `empty` | 15 | finished with an empty result |
| `error` | 16 | `is_error` or an error subtype, or a non-zero exit with no result |
| `timeout` | 17 | killed by the wall-clock limit of `runverdict run` |
| `malformed` | 18 | no result object in the output |
| `skipped` | 20 | another run holds the lock (the command did not start) |

`runverdict run` itself exits `127` when the command cannot be started (the shell convention), `2` on a usage error.

## Install

```bash
pip install git+https://github.com/iishnik/run-verdict
```

## Use

Wrap the command. Put `--output-format json` (or `stream-json`) on the `claude` command so there is a result to read:

```bash
runverdict run --timeout 900 --lock /tmp/nightly.lock --ledger ~/agent-runs.jsonl --name nightly \
  --on-fail 'curl -s -d "$RUNVERDICT_NAME: $RUNVERDICT_STATUS, $RUNVERDICT_REASON" https://ntfy.sh/my-topic' -- \
  claude -p "$(cat nightly.md)" --output-format json --permission-mode dontAsk \
  --allowedTools "Bash(npm test *)" --max-turns 20 --max-budget-usd 2
```

- `--timeout` kills the whole process group when the wall-clock limit passes.
- `--lock` makes a second run exit `20` immediately if the first is still going (launchd and cron do not stop overlaps).
- `--ledger` appends one JSON line per run: time, name, seconds, status, reason, cost, turns, names of denied tools. Tool inputs are not stored.
- `--on-fail` runs a shell command when the verdict is not `ok`, with `RUNVERDICT_STATUS`, `RUNVERDICT_REASON` and `RUNVERDICT_NAME` set.
- The output of the wrapped command is passed through unchanged; the verdict goes to stderr.

Classify a result you already saved:

```bash
runverdict classify result.json
claude -p "..." --output-format json | runverdict classify --json
```

As a library:

```python
from runverdict import classify, extract_result

verdict = classify(extract_result(output_text), exit_code=0)
if not verdict.ok:
    print(verdict.status, verdict.reason, verdict.denied_tools)
```

## launchd

```xml
<key>ProgramArguments</key>
<array>
  <string>/usr/local/bin/runverdict</string>
  <string>run</string><string>--timeout</string><string>900</string>
  <string>--lock</string><string>/tmp/nightly.lock</string>
  <string>--ledger</string><string>/Users/you/agent-runs.jsonl</string>
  <string>--</string>
  <string>/usr/local/bin/claude</string><string>-p</string><string>Run the nightly check</string>
  <string>--output-format</string><string>json</string>
</array>
```

launchd's exit status then tells you the verdict: non-zero means look at the ledger.

## What it does not do

- It does not judge whether the answer is good. `ok` means the run finished, was not refused, and said something.
- It reads the documented result fields (`is_error`, `subtype`, `terminal_reason`, `permission_denials`, `api_error`, `result`). The CLI is moving fast; the tests run against results recorded from a real CLI, and the version is in [`tests/fixtures/README.md`](tests/fixtures/README.md). If a field changes, a failing fixture test is the signal.
- `--max-budget-usd` is checked after each response, so spend can pass the cap. That is the CLI's behaviour; `runverdict` reports `budget` when it happens.

## Tests

```bash
pip install pytest
pytest -q
```

## License

MIT
