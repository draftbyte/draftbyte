# db-footprint

Measure the real cost of a program and print a pasteable **cost card** —
for maintainers proving "small" with numbers, not adjectives.

Single-file, Python 3.11+ stdlib only, offline. Not proof of anything: it
measures one binary on one machine at one moment.

## What it measures

| Metric | How | Caveat |
|---|---|---|
| File size (raw / stripped) | `stat`; stripped via `strip` on a temp copy (original untouched) | stripped only if `strip` exists and target is a real binary |
| Startup time | median of `--runs` full executions via `subprocess` + `time.perf_counter` | includes interpreter/OS launch overhead |
| Peak RSS | `resource.getrusage(RUSAGE_CHILDREN)` delta around one run | best-effort high-water mark; unavailable → stated, not guessed |

## Usage

```sh
# a script (shebang + executable, or .py run via python3)
python3 dbfootprint.py ./myscript.py

# a command on PATH with arguments
python3 dbfootprint.py "python3 mytool.py --quiet"

# tune the measurement
python3 dbfootprint.py ./mytool --runs 20 --warmup 3 --label "mytool v1.2"

# machine-readable
python3 dbfootprint.py ./mytool --json
```

## Cost card example (real output)

````
```
# Cost card: hello_cost.py
# measured 2026-12-04T... | db-footprint v0.1.0

File size (raw):      96.0 B
Startup time (median of 10 runs): 25.3 ms
Peak RSS:             9.0 MiB

Measured on this machine; not comparable across machines unless same host.
Startup time includes process launch overhead. Peak RSS is a high-water
mark and may include subprocesses spawned by the target.
```
````

Paste the fenced block into your README verbatim — including the footer.

## Safety

The tool runs whatever you point it at. It refuses targets whose basename
looks destructive (`rm`, `dd`, `mkfs`, ...) unless you pass
`--i-know-what-this-runs`. It never modifies the target file.

## Exit codes

- `0` measured
- `5` usage/IO error (missing file, non-executable target, failing target, refusal)

## Honest limits

- Measured on this machine; not comparable across machines unless same host.
- Startup time includes process launch overhead of the host OS.
- Peak RSS is a `getrusage` high-water mark and may include subprocesses
  spawned by the target; it is not an authoritative allocator report.
- File size says nothing about runtime dependencies not embedded in the file.
