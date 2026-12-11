import argparse
import http.client
import json
import math
import multiprocessing as mp
import os
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

REQUEST_TIMEOUT = 10.0
DRAIN_SECONDS = 12.0


class Client:
    def __init__(self, host: str, port: int):
        self._host = host
        self._port = port
        self._local = threading.local()

    def get(self, path: str) -> int:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = http.client.HTTPConnection(self._host, self._port, timeout=REQUEST_TIMEOUT)
            self._local.conn = conn
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            response.read()
            return response.status
        except Exception:
            conn.close()
            self._local.conn = None
            return 0


def _shoot(client: Client, path: str, scheduled: float, records: list) -> None:
    sent = time.monotonic()
    status = client.get(path)
    done = time.monotonic()
    records.append((scheduled, sent, done, status))


def _open_worker(args: tuple) -> list:
    host, port, paths, rate, t0, warmup, duration, threads, offset = args
    client = Client(host, port)
    records: list = []
    total = int((warmup + duration) * rate)
    interval = 1.0 / rate
    with ThreadPoolExecutor(max_workers=threads) as pool:
        for i in range(total):
            scheduled = t0 + offset + i * interval
            delay = scheduled - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            pool.submit(_shoot, client, paths[(i + int(offset * 1e6)) % len(paths)], scheduled, records)
    return records


def _closed_worker(args: tuple) -> list:
    host, port, paths, concurrency, t0, warmup, duration, offset = args
    client = Client(host, port)
    records: list = []
    end = t0 + warmup + duration
    lock = threading.Lock()

    def loop(index: int) -> None:
        local: list = []
        i = index
        while time.monotonic() < end:
            started = time.monotonic()
            status = client.get(paths[i % len(paths)])
            local.append((started, started, time.monotonic(), status))
            i += 1
        with lock:
            records.extend(local)

    threads = [threading.Thread(target=loop, args=(k + int(offset * 1e6),)) for k in range(concurrency)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return records


def _percentile(sorted_values: list, q: float) -> float:
    if not sorted_values:
        return float("nan")
    k = (len(sorted_values) - 1) * q
    lo = math.floor(k)
    hi = math.ceil(k)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def _average_in_system(records: list, window_start: float, window_end: float) -> float:
    events = []
    for scheduled, _sent, done, _status in records:
        events.append((scheduled, 1))
        events.append((done, -1))
    events.sort()
    area = 0.0
    current = 0
    last = window_start
    for moment, delta in events:
        if moment > window_end:
            break
        if moment > last:
            if moment > window_start:
                area += current * (moment - max(last, window_start))
            last = moment
        current += delta
    if window_end > last:
        area += current * (window_end - last)
    return area / (window_end - window_start)


def summarize(records: list, t0: float, warmup: float, duration: float, mode: str, target: float, extra: dict) -> dict:
    ws = t0 + warmup
    we = ws + duration
    measured = [r for r in records if ws <= r[0] < we]
    latencies = sorted((r[2] - r[0]) * 1000 for r in measured)
    completed_in_window = sum(1 for r in records if ws <= r[2] < we)
    ok = sum(1 for r in measured if 200 <= r[3] < 300)
    mean_w = statistics.fmean(latencies) / 1000 if latencies else float("nan")
    return {
        "mode": mode,
        "target_rps": target,
        "achieved_rps": completed_in_window / duration,
        "sent": len(measured),
        "non_2xx_share": 1 - ok / len(measured) if measured else float("nan"),
        "p50_ms": _percentile(latencies, 0.50),
        "p95_ms": _percentile(latencies, 0.95),
        "p99_ms": _percentile(latencies, 0.99),
        "mean_latency_s": mean_w,
        "avg_in_system": _average_in_system(records, ws, we),
        **extra,
    }


def run_open(url: str, paths: list, rate: float, warmup: float, duration: float, procs: int, threads: int) -> dict:
    parts = urlsplit(url)
    procs = max(1, min(procs, int(rate)))
    t0 = time.monotonic() + 1.5
    per_proc = rate / procs
    jobs = [
        (parts.hostname, parts.port or 80, paths, per_proc, t0, warmup, duration, threads, k / (procs * rate))
        for k in range(procs)
    ]
    with mp.Pool(procs) as pool:
        results = pool.map(_open_worker, jobs)
    records = [r for chunk in results for r in chunk]
    return summarize(records, t0, warmup, duration, "open", rate, {"procs": procs})


def run_closed(url: str, paths: list, concurrency: int, warmup: float, duration: float, procs: int) -> dict:
    parts = urlsplit(url)
    procs = max(1, min(procs, concurrency))
    t0 = time.monotonic() + 1.5
    base, rest = divmod(concurrency, procs)
    jobs = [
        (parts.hostname, parts.port or 80, paths, base + (1 if k < rest else 0), t0, warmup, duration, k / (procs * 1000.0))
        for k in range(procs)
    ]
    with mp.Pool(procs) as pool:
        results = pool.map(_closed_worker, jobs)
    records = [r for chunk in results for r in chunk]
    return summarize(records, t0, warmup, duration, "closed", float("nan"), {"concurrency": concurrency, "procs": procs})


def build_paths(base_path: str, ids_file: str | None) -> list:
    if ids_file is None:
        return [base_path]
    with open(ids_file, encoding="utf-8") as handle:
        ids = json.load(handle)
    return [f"{base_path}/{i}" for i in ids]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--path", default="/telemed-sessions")
    parser.add_argument("--ids-file")
    parser.add_argument("--mode", choices=("open", "closed"), default="open")
    parser.add_argument("--rate", type=float, default=100)
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--warmup", type=float, default=10)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--procs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--threads", type=int, default=64)
    parser.add_argument("--out")
    args = parser.parse_args()

    paths = build_paths(args.path, args.ids_file)
    if args.mode == "open":
        result = run_open(args.url, paths, args.rate, args.warmup, args.duration, args.procs, args.threads)
    else:
        result = run_closed(args.url, paths, args.concurrency, args.warmup, args.duration, args.procs)

    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
    print(text)


if __name__ == "__main__":
    main()
