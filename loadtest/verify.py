import json
import subprocess
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
COMPOSE = ["docker", "compose", "-f", "docker/docker-compose.yml", "--env-file", ".env"]

VALID = {
    "patient_code": "P-000123",
    "doctor": "Іваненко О.П.",
    "channel": "video",
    "started_at": "2026-03-01T09:30:00+02:00",
    "duration_min": 30,
    "status": "scheduled",
}


def call(method: str, path: str, body=None) -> tuple:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


def step(number: int, title: str, method: str, path: str, body=None) -> tuple:
    status, text = call(method, path, body)
    print(f"{number}. {method} {path} — {title}")
    if body is not None:
        print(f"   запит:    {json.dumps(body, ensure_ascii=False)}")
    print(f"   відповідь: {status} {text}".rstrip())
    return status, text


def wait_ready() -> None:
    for _ in range(200):
        try:
            if call("GET", "/healthz")[0] == 200:
                return
        except Exception:
            pass
        time.sleep(0.1)
    raise SystemExit("стенд не піднявся")


def main() -> None:
    wait_ready()
    _, text = step(1, "створення", "POST", "/telemed-sessions", VALID)
    created = json.loads(text)["id"]
    step(2, "перелік із фільтром за каналом", "GET", "/telemed-sessions?channel=video")
    step(3, "отримання за ідентифікатором", "GET", f"/telemed-sessions/{created}")
    replaced = {**VALID, "doctor": "Петренко І.С.", "channel": "audio", "duration_min": 45, "status": "completed"}
    step(4, "повна заміна", "PUT", f"/telemed-sessions/{created}", replaced)
    step(5, "читання після заміни", "GET", f"/telemed-sessions/{created}")
    step(6, "видалення", "DELETE", f"/telemed-sessions/{created}")
    step(7, "читання після видалення", "GET", f"/telemed-sessions/{created}")
    step(8, "повторне видалення", "DELETE", f"/telemed-sessions/{created}")
    step(9, "тривалість 120 хв", "POST", "/telemed-sessions", {**VALID, "duration_min": 120})
    step(10, "тривалість 0 хв", "POST", "/telemed-sessions", {**VALID, "duration_min": 0})
    step(11, "відсутні поля", "POST", "/telemed-sessions", {"patient_code": "P-1"})
    step(12, "клієнт передав id", "POST", "/telemed-sessions", {**VALID, "id": 5})
    step(13, "PUT неіснуючого запису", "PUT", "/telemed-sessions/999999", VALID)
    step(14, "limit за межами", "GET", "/telemed-sessions?limit=101")

    _, text = step(15, "створення запису перед перезапуском", "POST", "/telemed-sessions", VALID)
    kept = json.loads(text)["id"]

    print("16. docker compose down (томи зберігаються)")
    subprocess.run([*COMPOSE, "down"], check=True, capture_output=True)
    subprocess.run([*COMPOSE, "up", "-d"], check=True, capture_output=True)
    wait_ready()
    step(17, "запис після down і повторного up", "GET", f"/telemed-sessions/{kept}")

    print("18. docker compose down -v (томи видаляються)")
    subprocess.run([*COMPOSE, "down", "-v"], check=True, capture_output=True)
    subprocess.run([*COMPOSE, "up", "-d"], check=True, capture_output=True)
    wait_ready()
    step(19, "перелік після down -v", "GET", "/telemed-sessions")
    step(20, "стан /healthz після чистого старту", "GET", "/healthz")


if __name__ == "__main__":
    main()
