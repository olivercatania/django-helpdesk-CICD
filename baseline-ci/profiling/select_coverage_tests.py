import json
import os
import re
import subprocess
import sys
from pathlib import Path

BUDGET = 120

root = Path.cwd()
output = root / "baseline-ci/profiling"
profiles = output / "module-coverage"
profiles.mkdir(exist_ok=True)

source = root / "src/helpdesk"
modules = sorted(Path("tests").glob("test_*.py"))
candidates = []

# Phase 1: Profile every test module.
for i, module in enumerate(modules, 1):
    label = f"tests.{module.stem}"

    print(f"[{i}/{len(modules)}] Profiling {label}", flush=True)

    env = os.environ.copy()
    env["COVERAGE_FILE"] = str(profiles / ".coverage")

    report = profiles / f"{module.stem}.json"

    result = subprocess.run(
        [sys.executable, "-m", "coverage", "run",
         "--branch", "quicktest.py", label],
        env=env,
        capture_output=True,
        text=True
    )

    log = result.stdout + result.stderr
    (profiles / f"{module.stem}.log").write_text(log)

    if result.returncode != 0:
        raise RuntimeError(f"Tests failed: {label}")

    match = re.search(r"Found (\d+) test", log)

    if not match:
        raise RuntimeError(f"Cannot determine test count: {label}")

    count = int(match.group(1))

    if count == 0:
        continue

    subprocess.run(
        [sys.executable, "-m", "coverage", "json",
         "-o", str(report)],
        env=env,
        check=True,
        stdout=subprocess.DEVNULL
    )

    data = json.loads(report.read_text())

    lines = set()
    branches = set()

    for filename, info in data["files"].items():
        path = Path(filename).resolve()

        if not path.is_relative_to(source):
            continue

        lines.update(
            (filename, line)
            for line in info["executed_lines"]
        )

        branches.update(
            (filename, start, end)
            for start, end in info.get("executed_branches", [])
        )

    candidates.append({
        "label": label,
        "count": count,
        "lines": lines,
        "branches": branches
    })

if not any(c["branches"] for c in candidates):
    raise RuntimeError("No application branch coverage collected")

print("\nDiscovered tests:", sum(c["count"] for c in candidates))

# Phase 2: Greedy additional branch coverage selection.
selected = []
covered_lines = set()
covered_branches = set()
total = 0

while total < BUDGET:
    eligible = [
        c for c in candidates
        if c["count"] <= BUDGET - total
    ]

    if not eligible:
        break

    best = max(
        eligible,
        key=lambda c: (
            len(c["branches"] - covered_branches) / c["count"],
            len(c["lines"] - covered_lines) / c["count"],
            -c["count"]
        )
    )

    selected.append(best["label"])
    covered_lines.update(best["lines"])
    covered_branches.update(best["branches"])
    total += best["count"]
    candidates.remove(best)

    print(f"Selected {best['label']}: {total}/{BUDGET} tests")

destination = output / "coverage-smoke-tests.txt"
destination.write_text("\n".join(sorted(selected)) + "\n")

print("\nSelection complete")
print(f"Modules selected: {len(selected)}")
print(f"Tests selected: {total}")
print(f"Estimated covered statements: {len(covered_lines)}")
print(f"Estimated covered branches: {len(covered_branches)}")
print(f"Saved to: {destination}")
