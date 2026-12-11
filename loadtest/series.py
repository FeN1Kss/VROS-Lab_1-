import argparse
import json
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOADGEN = os.path.join(HERE, "loadgen.py")


def run_once(args: list, out: str) -> dict:
    subprocess.run([sys.executable, LOADGEN, *args, "--out", out], check=True, stdout=subprocess.DEVNULL)
    with open(out, encoding="utf-8") as handle:
        return json.load(handle)


def median_of(runs: list, key: str) -> float:
    return statistics.median(run[key] for run in runs)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--instances", type=int, required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--ids-file", default=os.path.join(HERE, "ids.json"))
    parser.add_argument("--rates", type=int, nargs="+", default=[10, 100, 500])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--warmup", type=float, default=10)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--pause", type=float, default=5)
    args = parser.parse_args()

    out_dir = os.path.join(HERE, "results", args.tag)
    os.makedirs(out_dir, exist_ok=True)
    table = []
    for rate in args.rates:
        runs = []
        for attempt in range(1, args.repeats + 1):
            out = os.path.join(out_dir, f"open_{rate}rps_run{attempt}.json")
            result = run_once(
                [
                    "--url", args.url, "--ids-file", args.ids_file, "--mode", "open", "--rate", str(rate),
                    "--warmup", str(args.warmup), "--duration", str(args.duration),
                ],
                out,
            )
            print(
                f"{args.tag} rate={rate} run={attempt} achieved={result['achieved_rps']:.1f} "
                f"p95={result['p95_ms']:.1f}ms non2xx={result['non_2xx_share']:.3f} L={result['avg_in_system']:.2f}",
                flush=True,
            )
            runs.append(result)
            time.sleep(args.pause)
        table.append(
            {
                "instances": args.instances,
                "target_rps": rate,
                "achieved_rps": median_of(runs, "achieved_rps"),
                "p50_ms": median_of(runs, "p50_ms"),
                "p95_ms": median_of(runs, "p95_ms"),
                "p99_ms": median_of(runs, "p99_ms"),
                "non_2xx_share": median_of(runs, "non_2xx_share"),
                "avg_in_system": median_of(runs, "avg_in_system"),
                "mean_latency_s": median_of(runs, "mean_latency_s"),
            }
        )

    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(table, handle, ensure_ascii=False, indent=2)

    print("\n| Інстансів | Задана, req/s | Досягнута, req/s | p50, мс | p95, мс | p99, мс | Не-2xx, % |")
    print("|---|---|---|---|---|---|---|")
    for row in table:
        print(
            f"| {row['instances']} | {row['target_rps']} | {row['achieved_rps']:.1f} | {row['p50_ms']:.1f} | "
            f"{row['p95_ms']:.1f} | {row['p99_ms']:.1f} | {row['non_2xx_share'] * 100:.2f} |"
        )


if __name__ == "__main__":
    main()
