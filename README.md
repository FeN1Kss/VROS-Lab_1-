# ЛР1. CRUD-сервіс «Телемедична консультація» 

# ЗК-61МП Чувіков Максим Варіант 26

Сервіс `/telemed-sessions` на FastAPI і PostgreSQL, балансувальник nginx, схема бази накочується Alembic. Повний опис проєктування, вимірювань і розрахунків у [звіті](report/Звіт_ЗК-61МП_Чувіков_Максим.md).

## Запуск однією командою

```
cp .env.example .env
docker compose -f docker/docker-compose.yml --env-file .env up -d --build
```

Сервіс доступний на `http://localhost:8080` (порт задає `LB_PORT` у `.env`).

Кількість вебінстансів задає змінна `WEB_REPLICAS`:

```
WEB_REPLICAS=2 docker compose -f docker/docker-compose.yml --env-file .env up -d
```

Зупинка зі збереженням даних: `docker compose -f docker/docker-compose.yml --env-file .env down`.
Зупинка з видаленням даних: додати `-v`.

## Навантаження

```
python loadtest/seed.py
python loadtest/series.py --tag web1 --instances 1
```

Сирі результати прогонів лежать у `loadtest/results/`.
