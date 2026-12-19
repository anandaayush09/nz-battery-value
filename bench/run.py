"""Run every engine at every size in its own container and record time and memory.

    docker build -t nz-battery-bench bench
    uv run python bench/build.py
    uv run python bench/run.py

The data is copied into a Docker volume first, so that reading through the Windows
file share is not what gets measured.
"""

import json
import math
import subprocess
from pathlib import Path

IMAGE, VOLUME = "nz-battery-bench", "nz-battery-bench-data"
ENGINES = ("duckdb", "polars", "pyspark", "pandas")
SIZES = (1, 3, 12, 36, 72)  # months of forecasts
REPEATS = 3
MEMORY, TIMEOUT = "3g", 1800
OUT = Path("results") / "engines.json"


def docker(*args: str, timeout: int = TIMEOUT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout
    )


def copy_data(data: Path) -> None:
    docker("volume", "rm", "-f", VOLUME).check_returncode()
    docker(
        "run",
        "--rm",
        "-v",
        f"{data.resolve()}:/src:ro",
        "-v",
        f"{VOLUME}:/data",
        IMAGE,
        "cp",
        "-r",
        "/src/forecasts",
        "/src/prices",
        "/data/",
        timeout=3600,
    ).check_returncode()


def once(engine: str, months: int) -> dict:
    name = f"nzb-bench-{engine}-{months}"
    try:
        done = docker(
            "run",
            "--rm",
            "--name",
            name,
            "--memory",
            MEMORY,
            "--memory-swap",
            MEMORY,
            "-v",
            f"{VOLUME}:/data:ro",
            IMAGE,
            "python",
            "/bench/query.py",
            engine,
            str(months),
        )
    except subprocess.TimeoutExpired:
        docker("rm", "-f", name)
        return {"failed": f"over {TIMEOUT} seconds"}
    if done.returncode:
        why = "out of memory" if done.returncode == 137 else done.stderr[-600:]
        return {"failed": why}
    return json.loads(done.stdout.splitlines()[-1])


def same(a: list, b: list) -> bool:
    return len(a) == len(b) and all(
        x[:2] == y[:2]
        and all(
            math.isclose(p, q, rel_tol=1e-6, abs_tol=1e-9)
            for p, q in zip(x[2:], y[2:], strict=True)
        )
        for x, y in zip(a, b, strict=True)
    )


def main() -> None:
    copy_data(Path("data") / "bench")
    cases, answers = [], {}
    for months in SIZES:
        for engine in ENGINES:
            runs = []
            for _ in range(REPEATS):
                run = once(engine, months)
                runs.append(run)
                if "failed" in run:
                    break
                result = run.pop("result")
                if not same(answers.setdefault(months, result), result):
                    raise SystemExit(f"{engine} disagrees at {months} months")
            case = {"engine": engine, "months": months}
            if "failed" in runs[-1]:
                case["failed"] = runs[-1]["failed"]
            else:
                times = sorted(r["seconds"] for r in runs)
                case.update(
                    rows_joined=runs[0]["rows_joined"],
                    cpus=runs[0]["cpus"],
                    median_seconds=times[len(times) // 2],
                    fastest_seconds=times[0],
                    slowest_seconds=times[-1],
                    peak_memory_mb=max(r["peak_memory_mb"] for r in runs),
                )
            cases.append(case)
            print(json.dumps(case), flush=True)
            OUT.write_text(
                json.dumps(
                    {
                        "memory_limit": MEMORY,
                        "repeats": REPEATS,
                        "cases": cases,
                        "answers": answers,
                    },
                    indent=1,
                )
                + "\n",
                encoding="ascii",
                newline="\n",
            )


if __name__ == "__main__":
    main()
