"""PostgreSQL. Одно соединение на запрос, без ORM.

Таблицы:
- tasks, cities  — сохранённые метки;
- solutions      — посчитанные маршруты;
- logs           — журнал действий;
- last_deleted   — ровно одно последнее удалённое задание (id всегда 1).
"""

import json
import logging
import os
import time

import psycopg

log = logging.getLogger("tsp")

TABLES = [
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id SERIAL PRIMARY KEY,
        name TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cities (
        id SERIAL PRIMARY KEY,
        task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        x DOUBLE PRECISION NOT NULL,
        y DOUBLE PRECISION NOT NULL,
        pos INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS solutions (
        id SERIAL PRIMARY KEY,
        task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
        algorithm TEXT NOT NULL,
        distance DOUBLE PRECISION NOT NULL,
        order_json TEXT NOT NULL,
        steps_json TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS logs (
        id SERIAL PRIMARY KEY,
        action TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS last_deleted (
        id INTEGER PRIMARY KEY,
        task_name TEXT NOT NULL,
        payload TEXT NOT NULL,
        deleted_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
]


def database_url():
    # В docker-compose свой URL на сервис db:5432.
    # Этот адрес — если API запускают на хосте: порт 8080 проброшен на Postgres.
    return os.environ.get("DATABASE_URL", "postgresql://tsp:tsp@localhost:8080/tsp")


def _connect():
    return psycopg.connect(database_url(), connect_timeout=3)


def _run(work):
    conn = _connect()
    try:
        with conn.cursor() as cur:
            result = work(cur)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _write_log(cur, action, message):
    log.info("%s: %s", action, message)
    cur.execute(
        "INSERT INTO logs (action, message) VALUES (%s, %s)",
        (action, message),
    )


def init_db():
    last_error = None
    conn = None
    for attempt in range(1, 31):
        try:
            conn = _connect()
            break
        except Exception as exc:
            last_error = exc
            log.info("Жду PostgreSQL, попытка %s: %s", attempt, exc)
            time.sleep(1)
    if conn is None:
        raise RuntimeError(f"Нет подключения к PostgreSQL: {last_error}")
    try:
        with conn.cursor() as cur:
            for statement in TABLES:
                cur.execute(statement)
        conn.commit()
    finally:
        conn.close()
    log.info("Таблицы готовы")


def add_log(action, message):
    def work(cur):
        _write_log(cur, action, message)

    _run(work)


def create_task(name, cities):
    def work(cur):
        cur.execute("INSERT INTO tasks (name) VALUES (%s) RETURNING id", (name,))
        task_id = cur.fetchone()[0]
        _insert_cities(cur, task_id, cities)
        _write_log(cur, "save", f"Сохранено задание «{name}» (id={task_id}, городов: {len(cities)})")
        return task_id

    return _run(work)


def update_task(task_id, name, cities):
    def work(cur):
        cur.execute("SELECT 1 FROM tasks WHERE id = %s", (task_id,))
        if cur.fetchone() is None:
            return False
        cur.execute(
            "SELECT name, x, y FROM cities WHERE task_id = %s ORDER BY pos",
            (task_id,),
        )
        old = [{"name": item[0], "x": item[1], "y": item[2]} for item in cur.fetchall()]
        cur.execute("UPDATE tasks SET name = %s WHERE id = %s", (name, task_id))
        if not _same_cities(old, cities):
            cur.execute("DELETE FROM cities WHERE task_id = %s", (task_id,))
            # Старый маршрут считался по другим точкам — его убираем.
            cur.execute("DELETE FROM solutions WHERE task_id = %s", (task_id,))
            _insert_cities(cur, task_id, cities)
        _write_log(cur, "update", f"Обновлено задание «{name}» (id={task_id}, городов: {len(cities)})")
        return True

    return _run(work)


def list_tasks():
    def work(cur):
        cur.execute(
            """
            SELECT t.id, t.name, COUNT(c.id),
                   to_char(t.created_at, 'YYYY-MM-DD HH24:MI:SS')
            FROM tasks t
            LEFT JOIN cities c ON c.task_id = t.id
            GROUP BY t.id
            ORDER BY t.id DESC
            """
        )
        return [
            {"id": row[0], "name": row[1], "city_count": row[2], "created_at": row[3]}
            for row in cur.fetchall()
        ]

    return _run(work)


def get_task(task_id):
    def work(cur):
        cur.execute(
            """
            SELECT name, to_char(created_at, 'YYYY-MM-DD HH24:MI:SS')
            FROM tasks WHERE id = %s
            """,
            (task_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        cur.execute(
            "SELECT name, x, y FROM cities WHERE task_id = %s ORDER BY pos",
            (task_id,),
        )
        cities = [{"name": item[0], "x": item[1], "y": item[2]} for item in cur.fetchall()]
        cur.execute(
            """
            SELECT algorithm, distance, order_json, steps_json,
                   to_char(created_at, 'YYYY-MM-DD HH24:MI:SS')
            FROM solutions
            WHERE task_id = %s
            ORDER BY id DESC
            LIMIT 1
            """,
            (task_id,),
        )
        found = cur.fetchone()
        solution = None
        if found is not None:
            solution = {
                "algorithm": found[0],
                "distance": found[1],
                "order": json.loads(found[2]),
                "steps": json.loads(found[3]),
                "created_at": found[4],
            }
        return {
            "id": task_id,
            "name": row[0],
            "created_at": row[1],
            "cities": cities,
            "solution": solution,
        }

    return _run(work)


def delete_task(task_id):
    def work(cur):
        cur.execute("SELECT name FROM tasks WHERE id = %s", (task_id,))
        row = cur.fetchone()
        if row is None:
            return False
        name = row[0]
        cur.execute(
            "SELECT name, x, y FROM cities WHERE task_id = %s ORDER BY pos",
            (task_id,),
        )
        cities = [{"name": item[0], "x": item[1], "y": item[2]} for item in cur.fetchall()]
        payload = json.dumps({"name": name, "cities": cities}, ensure_ascii=False)
        cur.execute(
            """
            INSERT INTO last_deleted (id, task_name, payload)
            VALUES (1, %s, %s)
            ON CONFLICT (id) DO UPDATE
            SET task_name = EXCLUDED.task_name,
                payload = EXCLUDED.payload,
                deleted_at = now()
            """,
            (name, payload),
        )
        cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        _write_log(cur, "delete", f"Удалено задание «{name}» (id={task_id})")
        return True

    return _run(work)


def get_last_deleted():
    def work(cur):
        cur.execute(
            """
            SELECT task_name, payload, to_char(deleted_at, 'YYYY-MM-DD HH24:MI:SS')
            FROM last_deleted WHERE id = 1
            """
        )
        row = cur.fetchone()
        if row is None:
            return None
        data = json.loads(row[1])
        return {"name": row[0], "cities": data["cities"], "deleted_at": row[2]}

    return _run(work)


def restore_last_deleted():
    def work(cur):
        cur.execute("SELECT payload FROM last_deleted WHERE id = 1")
        row = cur.fetchone()
        if row is None:
            return None
        data = json.loads(row[0])
        cur.execute("DELETE FROM last_deleted WHERE id = 1")
        cur.execute("INSERT INTO tasks (name) VALUES (%s) RETURNING id", (data["name"],))
        task_id = cur.fetchone()[0]
        _insert_cities(cur, task_id, data["cities"])
        _write_log(
            cur,
            "restore",
            f"Восстановлено задание «{data['name']}» (новый id={task_id})",
        )
        return task_id

    return _run(work)


def save_solution(task_id, result):
    def work(cur):
        cur.execute(
            """
            INSERT INTO solutions (task_id, algorithm, distance, order_json, steps_json)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                task_id,
                result["algorithm"],
                result["distance"],
                json.dumps(result["order"]),
                json.dumps(result["steps"], ensure_ascii=False),
            ),
        )

    _run(work)


def list_logs(limit=300):
    def work(cur):
        cur.execute(
            """
            SELECT action, message, to_char(created_at, 'YYYY-MM-DD HH24:MI:SS')
            FROM logs
            ORDER BY id DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = [
            {"action": row[0], "message": row[1], "created_at": row[2]}
            for row in cur.fetchall()
        ]
        rows.reverse()
        return rows

    return _run(work)


def activity_stats():
    """Сколько раз каждое действие встречалось в журнале."""

    def work(cur):
        cur.execute(
            """
            SELECT action, COUNT(*)
            FROM logs
            GROUP BY action
            ORDER BY COUNT(*) DESC, action
            """
        )
        return [{"action": row[0], "count": int(row[1])} for row in cur.fetchall()]

    return _run(work)


def _same_cities(old, new):
    if len(old) != len(new):
        return False
    for left, right in zip(old, new):
        if left["name"] != right["name"]:
            return False
        if abs(left["x"] - right["x"]) > 1e-9 or abs(left["y"] - right["y"]) > 1e-9:
            return False
    return True


def _insert_cities(cur, task_id, cities):
    for index, city in enumerate(cities):
        cur.execute(
            "INSERT INTO cities (task_id, name, x, y, pos) VALUES (%s, %s, %s, %s, %s)",
            (task_id, city["name"], city["x"], city["y"], index),
        )
