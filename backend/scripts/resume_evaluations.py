"""Resume M6 without replacing first attempts. Run from backend as a module."""
import argparse
import json
import time
from pathlib import Path
import httpx
from scripts.run_evaluations import CASES, run_one, save, summary

BASE = "https://twiggy-genie-55d7.onrender.com"


def validate(rows):
    known = {c["id"]: c["text"] for c in CASES}
    seen = set()
    for r in rows:
        i = r["id"]
        if i in seen or i not in known or known[i] != r["prompt"]:
            raise ValueError(f"Duplicate or mismatched record {i}")
        if r["status"] not in {"ERROR", "REVIEW", "FAIL", "PASS"}:
            raise ValueError(f"Invalid status for {i}")
        seen.add(i)
    return seen


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def report(folder, state):
    first, retries = state["first"], state["retries"]
    save(folder, first)
    if retries:
        target = folder / "retry_only"
        target.mkdir(exist_ok=True)
        save(target, retries)
        latest = {r["id"]: r for r in first + retries}
        updated = folder / "after_retry"
        updated.mkdir(exist_ok=True)
        save(updated, list(latest.values()))
        measured = [r["cost_usd"] for r in first+retries if r.get("cost_usd") is not None]
        with (updated / "evaluation_summary.md").open("a", encoding="utf-8") as f:
            f.write(f"\nAfter one separate retry for {len(retries)} cases. "
                    "Includes the latest result per ID. Report first attempts separately.\n")
            if measured:
                f.write(f"Combined known cost USD {sum(measured):.6f} "
                        f"({len(measured)}/{len(first)+len(retries)} attempts measured).\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Original run directory")
    parser.add_argument("--delay", type=int, default=65, help="Seconds between attempts")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--plan", action="store_true", help="Show remaining IDs offline")
    parser.add_argument("--base", default=BASE)
    args = parser.parse_args()
    if args.delay < 0:
        parser.error("Delay must be nonnegative")
    original = read(args.folder / "evaluation_results.json")
    validate(original)
    dest = args.folder / "continued"
    checkpoint = dest / "checkpoint.json"
    state = read(checkpoint) if checkpoint.exists() else dict(
        first=original.copy(), retries=[], base=args.base, next_time=0)
    first, retries = state["first"], state["retries"]
    seen, repeated = validate(first), validate(retries)
    if first[:len(original)] != original or args.base != state["base"]:
        parser.error("Seed file or server changed. Use the original folder and server.")
    missing = [c for c in CASES if c["id"] not in seen]
    errors = {r["id"] for r in first if r["status"] == "ERROR"}
    if args.retry_errors and missing:
        parser.error("Complete all first attempts before retrying errors.")
    eligible = [c for c in CASES if c["id"] in errors - repeated]
    queue = eligible if args.retry_errors else missing
    print("First attempts saved:", len(first), "Retries saved:", len(retries))
    print("Pending IDs:", [c["id"] for c in queue], flush=True)
    if args.plan:
        return
    dest.mkdir(exist_ok=True)
    print("Output:", dest, flush=True)
    write(checkpoint, state)
    report(dest, state)
    streak = 0
    with httpx.Client(base_url=args.base.rstrip("/"), timeout=180) as client:
        for case in queue:
            pause = state["next_time"] - time.time()
            if pause > 0:
                print(f"Cooling down {pause:.0f}s", flush=True)
                time.sleep(pause)
            print("Attempting", case["id"], flush=True)
            row = run_one(client, case)
            (retries if args.retry_errors else first).append(row)
            streak = streak + 1 if row["status"] == "ERROR" else 0
            delay = max(args.delay, min(300, 75 * 2**(streak-1))) if streak else args.delay
            state["next_time"] = time.time() + delay
            write(checkpoint, state)
            report(dest, state)
            print(row["id"], row["status"], row["reason"], "models", row["model_calls"],
                  "tools", row["tool_calls"], "seconds", row["seconds"], flush=True)
            if streak >= 3:
                print("Three consecutive new errors. Check the server before resuming.")
                raise SystemExit(1)
    print(summary(first))
    if retries:
        print("Retry outcomes:", [(r["id"], r["status"]) for r in retries])
    print("First attempts are preserved in", dest)


if __name__ == "__main__":
    main()
