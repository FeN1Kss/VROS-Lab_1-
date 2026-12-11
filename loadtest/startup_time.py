import statistics
import subprocess
import time
import urllib.request

COMPOSE = ["docker", "compose", "-f", "docker/docker-compose.yml", "--env-file", ".env"]


def first_ok(url: str, started: float) -> float:
    while True:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return time.monotonic() - started
        except Exception:
            pass
        time.sleep(0.05)


def main() -> None:
    results = []
    for attempt in range(1, 4):
        subprocess.run([*COMPOSE, "down", "-v"], check=True, capture_output=True)
        started = time.monotonic()
        up = subprocess.Popen([*COMPOSE, "up", "-d"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elapsed = first_ok("http://127.0.0.1:8080/healthz", started)
        up.wait()
        results.append(elapsed)
        print(f"запуск {attempt}: {elapsed:.2f} с", flush=True)
    print(f"медіана: {statistics.median(results):.2f} с")


if __name__ == "__main__":
    main()
