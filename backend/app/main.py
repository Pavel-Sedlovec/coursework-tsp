"""HTTP API. Окно Qt ходит только сюда, в базу само не лезет."""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.tsp import TITLES, prepare, solve

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    yield


app = FastAPI(title="Задача коммивояжёра", lifespan=lifespan)


class CityIn(BaseModel):
    name: str
    x: float
    y: float


class TaskIn(BaseModel):
    name: str
    cities: list[CityIn]


class SolveIn(BaseModel):
    algorithm: str = Field(description="brute или nearest")
    task_id: int | None = None
    cities: list[CityIn] | None = None


def _cities_or_400(cities: list[CityIn]):
    try:
        return prepare([item.model_dump() for item in cities])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _task_or_400(body: TaskIn):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="У задания должно быть название")
    if len(name) > 120:
        raise HTTPException(status_code=400, detail="Название слишком длинное")
    return name, _cities_or_400(body.cities)


def _with_title(task):
    if task and task.get("solution"):
        code = task["solution"]["algorithm"]
        task["solution"]["algorithm_title"] = TITLES.get(code, code)
        task["solution"]["route"] = [
            task["cities"][index]["name"]
            for index in task["solution"]["order"]
            if 0 <= index < len(task["cities"])
        ]
    return task


@app.get("/")
def root():
    return {"service": "tsp", "docs": "/docs", "health": "/health"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/tasks")
def get_tasks():
    return db.list_tasks()


@app.post("/tasks")
def post_task(body: TaskIn):
    name, cities = _task_or_400(body)
    task_id = db.create_task(name, cities)
    return _with_title(db.get_task(task_id))


@app.get("/tasks/{task_id}")
def get_task(task_id: int):
    task = db.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return _with_title(task)


@app.put("/tasks/{task_id}")
def put_task(task_id: int, body: TaskIn):
    name, cities = _task_or_400(body)
    if not db.update_task(task_id, name, cities):
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return _with_title(db.get_task(task_id))


@app.delete("/tasks/{task_id}")
def remove_task(task_id: int):
    if not db.delete_task(task_id):
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return {"ok": True}


@app.get("/last-deleted")
def last_deleted():
    return db.get_last_deleted()


@app.post("/restore")
def restore():
    task_id = db.restore_last_deleted()
    if task_id is None:
        raise HTTPException(status_code=404, detail="Нет удалённого задания")
    return _with_title(db.get_task(task_id))


@app.post("/solve")
def solve_route(body: SolveIn):
    if body.cities is not None:
        raw = [item.model_dump() for item in body.cities]
    elif body.task_id is not None:
        task = db.get_task(body.task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Задание не найдено")
        raw = task["cities"]
    else:
        raise HTTPException(status_code=400, detail="Нужны города или id задания")

    started = time.perf_counter()
    try:
        result = solve(raw, body.algorithm)
        result["elapsed_seconds"] = time.perf_counter() - started
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if body.task_id is not None:
        if db.get_task(body.task_id) is None:
            raise HTTPException(status_code=404, detail="Задание не найдено")
        db.save_solution(body.task_id, result)

    route = " → ".join(result["route"] + [result["route"][0]])
    db.add_log(
        "solve",
        f"{result['algorithm_title']}: длина {result['distance']:.3f}. {route}",
    )
    return result


@app.get("/logs")
def logs():
    return db.list_logs()


@app.get("/stats")
def stats():
    """Активность по журналу: сколько раз каждое действие."""
    return db.activity_stats()
