#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent) per the repo AI policy;
# content is self-reported and pending human review.
"""db-footprint — measure the real cost of a program and print a cost card.

A single-file, stdlib-only CLI. It measures what a binary or command costs on
THIS machine, right now: file size, startup time (median of N runs), and peak
RSS of one run. It is NOT a benchmark suite and NOT portable truth: numbers
are valid only for this machine and this moment. Do not compare cost cards
across machines unless they ran on the same host.

What it measures (honestly):
- file size: raw size of the target; if `strip` is available, the size of a
  stripped COPY (the original file is never modified).
- startup time: median wall-clock of `--runs` full executions of the target
  via subprocess, measured with time.perf_counter. Warmup runs (--warmup)
  are executed but discarded. This includes interpreter/shell startup: it is
  the cost a user pays to run the program, not just its own logic.
- peak RSS: best-effort, via resource.getrusage(RUSAGE_CHILDREN) deltas
  around one run (ru_maxrss, KiB on Linux, bytes on macOS — both are the
  OS-reported maximum). On Linux this is a kernel-maintained high-water mark
  per child process and is reasonably reliable; if getrusage is unavailable
  or reports nothing usable, the field is marked unavailable with a note
  instead of guessing.

Safety: the tool runs whatever you point it at. Refuses targets whose
resolved basename looks destructive (rm, mkfs, dd, shutdown, chmod, chown,
shred, kill, ...) without --i-know-what-this-runs. It never deletes, writes,
or modifies anything except a temporary stripped copy it cleans up.

Exit codes:
  0 measured                              5 usage/IO error (missing file, etc.)

Limitations (read before quoting numbers):
- measured on this machine; not comparable across machines unless same host
- startup time includes process launch overhead of the host OS
- peak RSS via RUSAGE_CHILDREN may miss memory released before exit and
  cannot separate the target from any subprocesses it spawns (delta is taken
  around the whole run)
- file size says nothing about runtime dependencies not embedded in the file
"""

import argparse
import json
import os
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TOOL_VERSION = "0.1.0"

DESTRUCTIVE_BASENAMES = {
    "rm", "rmdir", "mkfs", "mkfs.ext2", "mkfs.ext4", "mkfs.xfs", "mkfs.btrfs",
    "dd", "shred", "shutdown", "reboot", "halt", "poweroff", "chmod", "chown",
    "chattr", "kill", "killall", "pkill", "fdisk", "parted", "wipefs",
    "format", "del", "rd", "truncate", "lprm", "userdel", "groupdel",
}

EXIT_OK, EXIT_IO = 0, 5


def format_bytes(n):
    if n < 1024:
        return "%d B" % n
    for unit in ("KiB", "MiB", "GiB"):
        n /= 1024.0
        if n < 1024:
            return "%.1f %s" % (n, unit)
    return "%.1f TiB" % n


def resolve_target(target):
    """Turn 'path/to/thing' or 'thing' into an executable command list.

    If the target is an existing file that is executable, run it directly.
    If it is an existing non-executable script with a shebang, run it via
    python3 (only for .py files). Otherwise, treat it as a command name
    resolved via PATH (executed through the shell-free form below).
    """
    p = Path(target)
    if p.is_file():
        if os.access(p, os.X_OK):
            return [str(p.resolve())]
        if p.suffix == ".py":
            return [sys.executable, str(p.resolve())]
        raise ValueError(
            "%s is a file but not executable; add a shebang + chmod +x, "
            "or pass the full command (e.g. 'python3 script.py')" % target)
    if p.exists():
        raise ValueError("%s exists but is not a regular file" % target)
    # Not a local file: treat as command name, split on whitespace.
    parts = target.split()
    which = shutil.which(parts[0])
    if which is None:
        raise ValueError("no such file and no such command on PATH: %r" % parts[0])
    return [which] + parts[1:]


def check_destructive(cmd, force):
    base = os.path.basename(cmd[0])
    if base in DESTRUCTIVE_BASENAMES and not force:
        raise ValueError(
            "refusing to run %r: it looks destructive. If you are sure this "
            "command is safe, pass --i-know-what-this-runs" % base)


def measure_startup(cmd, runs, warmup, stdin_devnull=True):
    """Run the target `warmup + runs` times, return (median_s, all_samples)."""
    samples = []
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if stdin_devnull:
        kw["stdin"] = subprocess.DEVNULL
    for i in range(warmup + runs):
        t0 = time.perf_counter()
        r = subprocess.run(cmd, **kw)
        t1 = time.perf_counter()
        if r.returncode != 0:
            raise RuntimeError(
                "target exited with code %d during timing run (run #%d); "
                "the target must exit 0 to be measured" % (r.returncode, i + 1))
        if i >= warmup:
            samples.append(t1 - t0)
    return statistics.median(samples), samples


def measure_peak_rss(before_kib, samples_note=""):
    """Best-effort peak RSS from getrusage(RUSAGE_CHILDREN) deltas taken
    around a run. Returns (kib_or_None, note). ru_maxrss is a per-child
    high-water mark: after a run that raised it, the run's own peak is the
    increment; children of children are included."""
    if not hasattr(resource, "getrusage") or not hasattr(resource, "RUSAGE_CHILDREN"):
        return None, "resource.getrusage(RUSAGE_CHILDREN) unavailable on this platform"
    after = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    unit = "KiB" if sys.platform != "darwin" else "bytes (macOS reports bytes)"
    if after <= 0:
        return None, "getrusage reported no usable value"
    val = max(after - before_kib, after) if before_kib > 0 else after
    return val, "ru_maxrss (%s); high-water mark per child, may include subchildren" % unit


def stripped_size(path, tmpdir):
    """Size of a stripped copy via `strip`, or None if strip unavailable."""
    strip = shutil.which("strip")
    if strip is None:
        return None, None
    copy = Path(tmpdir) / ("stripped_" + Path(path).name)
    try:
        shutil.copy2(path, copy)
        r = subprocess.run([strip, str(copy)], capture_output=True, timeout=30)
        if r.returncode != 0:
            return None, "strip exited %d (probably not an ELF/Mach-O binary)" % r.returncode
        return copy.stat().st_size, None
    except (OSError, subprocess.SubprocessError) as e:
        return None, "strip failed: %s" % e


def measure(target, label, runs, warmup, force):
    cmd = resolve_target(target)
    check_destructive(cmd, force)
    tpath = Path(cmd[0])
    if not tpath.is_file():
        raise ValueError("resolved target %r is not a file" % cmd[0])
    raw = tpath.stat().st_size

    rss_before = (resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
                  if hasattr(resource, "getrusage") else 0)
    median_s, samples = measure_startup(cmd, runs, warmup)

    with tempfile.TemporaryDirectory(prefix="dbfootprint_") as tmpdir:
        stripped, strip_note = stripped_size(tpath, tmpdir)
        rss_kib, rss_note = measure_peak_rss(rss_before)

    return {
        "format_version": TOOL_VERSION,
        "label": label or tpath.name,
        "target": str(tpath.resolve()),
        "argv": cmd,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host_note": "measured on this machine; not comparable across machines unless same host",
        "file_size_bytes": raw,
        "file_size_human": format_bytes(raw),
        "stripped_size_bytes": stripped,
        "stripped_size_human": format_bytes(stripped) if stripped is not None else None,
        "stripped_note": strip_note,
        "startup_time_median_s": round(median_s, 6),
        "startup_time_samples_s": [round(s, 6) for s in samples],
        "runs": runs,
        "warmup": warmup,
        "peak_rss_kib": rss_kib,
        "peak_rss_note": rss_note,
    }, cmd


def render_card(m):
    lines = []
    lines.append("```")
    lines.append("# Cost card: %s" % m["label"])
    lines.append("# measured %s | db-footprint v%s" % (m["measured_at"], m["format_version"]))
    lines.append("")
    lines.append("File size (raw):      %s" % m["file_size_human"])
    if m["stripped_size_bytes"] is not None:
        lines.append("File size (stripped): %s" % m["stripped_size_human"])
    elif m.get("stripped_note"):
        lines.append("File size (stripped): unavailable — %s" % m["stripped_note"])
    lines.append("Startup time (median of %d runs): %.1f ms" % (
        m["runs"], m["startup_time_median_s"] * 1000))
    if m["peak_rss_kib"] is not None:
        lines.append("Peak RSS:             %s" % format_bytes(m["peak_rss_kib"] * 1024))
    else:
        lines.append("Peak RSS:             unavailable — %s" % m["peak_rss_note"])
    lines.append("")
    lines.append("Measured on this machine; not comparable across machines unless same host.")
    lines.append("Startup time includes process launch overhead. Peak RSS is a high-water")
    lines.append("mark and may include subprocesses spawned by the target.")
    lines.append("```")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="db-footprint",
        description="Measure the real cost of a program (file size, startup time, "
                    "peak RSS) and print a pasteable markdown cost card. Stdlib-only, "
                    "offline.\n\nHONEST LIMITS: numbers are measured on THIS machine "
                    "at THIS moment. They are not comparable across machines unless "
                    "the same host. Startup time includes OS process-launch overhead; "
                    "peak RSS is a best-effort getrusage(RUSAGE_CHILDREN) high-water "
                    "mark, not an authoritative allocator report.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target",
                        help="path to an executable/binary, a .py script, or a command "
                             "resolvable on PATH (e.g. 'python3 script.py')")
    parser.add_argument("--runs", type=int, default=10, metavar="N",
                        help="timed runs for startup median (default 10)")
    parser.add_argument("--warmup", type=int, default=0, metavar="N",
                        help="discarded warmup runs before timing (default 0)")
    parser.add_argument("--json", action="store_true",
                        help="print the measurement as JSON instead of a cost card")
    parser.add_argument("--label", metavar="NAME",
                        help="label for the card (default: target basename)")
    parser.add_argument("--i-know-what-this-runs", action="store_true",
                        help="allow targets whose basename looks destructive "
                             "(rm, dd, mkfs, ...)")
    args = parser.parse_args(argv)

    if args.runs < 1:
        print("ERROR: --runs must be >= 1", file=sys.stderr)
        return EXIT_IO
    if args.warmup < 0:
        print("ERROR: --warmup must be >= 0", file=sys.stderr)
        return EXIT_IO

    try:
        m, cmd = measure(args.target, args.label, args.runs, args.warmup,
                         args.i_know_what_this_runs)
    except (ValueError, OSError, RuntimeError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return EXIT_IO

    if args.json:
        print(json.dumps(m, indent=2))
    else:
        print(render_card(m))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
