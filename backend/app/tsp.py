"""Задача коммивояжёра (TSP).

Нужно обойти каждый город ровно один раз и вернуться в старт
так, чтобы путь был как можно короче. Это замкнутый цикл.
Задача NP-трудная: точного быстрого алгоритма не ждут,
полный перебор смотрит (n - 1)! маршрутов.

Старт всегда первая метка в списке. Для перебора это не теряет
оптимум: любой цикл можно повернуть, чтобы он начинался с неё.
Оба направления (туда и обратно) перебор тоже проверяет.

Алгоритмы:
- brute   — полный перебор, ответ точный, до 10 городов;
- nearest — ближайший сосед, быстро, оптимум не обещает.
"""

import itertools
import math

BRUTE_LIMIT = 10

TITLES = {
    "brute": "Полный перебор",
    "nearest": "Ближайший сосед",
}

# На этом наборе сосед ошибается: длина 22 против 20 + sqrt(2) у перебора.
EXAMPLE = [
    {"name": "База", "x": 0, "y": 0},
    {"name": "Цех", "x": 1, "y": 0},
    {"name": "Склад", "x": 10, "y": 0},
    {"name": "Порт", "x": 10, "y": 1},
    {"name": "Офис", "x": 1, "y": 1},
]


def distance(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def route_length(cities, order):
    total = 0.0
    for index in range(len(order)):
        nxt = (index + 1) % len(order)
        total += distance(cities[order[index]], cities[order[nxt]])
    return total


def cycle_text(cities, order):
    names = [cities[index]["name"] for index in order]
    names.append(cities[order[0]]["name"])
    return " → ".join(names)


def prepare(cities):
    if len(cities) < 2:
        raise ValueError("Нужно минимум два города")
    cleaned = []
    for city in cities:
        name = str(city.get("name", "")).strip()
        if not name:
            raise ValueError("У каждого города должно быть имя")
        try:
            x = float(city["x"])
            y = float(city["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Координаты должны быть числами") from exc
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Координаты должны быть обычными числами")
        cleaned.append({"name": name, "x": x, "y": y})
    names = [city["name"] for city in cleaned]
    if len(set(names)) != len(names):
        raise ValueError("Имена городов должны различаться")
    return cleaned


def solve_brute(cities):
    count = len(cities)
    if count > BRUTE_LIMIT:
        raise ValueError(
            f"Полный перебор только до {BRUTE_LIMIT} городов: дальше (n-1)! слишком велик. "
            "Возьми алгоритм nearest."
        )
    best_order = None
    best_distance = math.inf
    checked = 0
    # Город 0 закреплён. Перебираем порядок остальных.
    for perm in itertools.permutations(range(1, count)):
        checked += 1
        order = (0,) + perm
        length = route_length(cities, order)
        if length < best_distance:
            best_distance = length
            best_order = order
    order = list(best_order)
    steps = [
        (
            f"Старт зафиксирован на первой метке «{cities[0]['name']}»: "
            "цикл можно повернуть, длина от этого не меняется."
        ),
        f"Проверено маршрутов: {checked}. Это (n-1)! при n = {count}.",
        f"Кратчайший цикл: {cycle_text(cities, order)}.",
        f"Длина: {best_distance:.3f}.",
    ]
    return _result("brute", cities, order, best_distance, steps)


def solve_nearest(cities):
    count = len(cities)
    unvisited = set(range(1, count))
    order = [0]
    steps = [
        (
            f"Старт: «{cities[0]['name']}». "
            "Дальше каждый раз выбирается ближайший ещё не посещённый город."
        )
    ]
    while unvisited:
        current = order[-1]
        # При равной дистанции берём меньший номер — так результат не скачет.
        nxt = min(unvisited, key=lambda j: (distance(cities[current], cities[j]), j))
        step = distance(cities[current], cities[nxt])
        steps.append(
            f"Из «{cities[current]['name']}» идём в «{cities[nxt]['name']}» "
            f"— ближайший, расстояние {step:.3f}."
        )
        unvisited.remove(nxt)
        order.append(nxt)
    back = distance(cities[order[-1]], cities[0])
    steps.append(f"Возврат в «{cities[0]['name']}», расстояние {back:.3f}.")
    total = route_length(cities, order)
    steps.append(
        f"Итого длина цикла: {total:.3f}. Это жадный алгоритм, оптимум не гарантирован."
    )
    return _result("nearest", cities, order, total, steps)


def solve(cities, algorithm):
    prepared = prepare(cities)
    if algorithm == "brute":
        return solve_brute(prepared)
    if algorithm == "nearest":
        return solve_nearest(prepared)
    raise ValueError("Алгоритм должен быть brute или nearest")


def _result(algorithm, cities, order, length, steps):
    return {
        "algorithm": algorithm,
        "algorithm_title": TITLES[algorithm],
        "distance": length,
        "order": list(order),
        "route": [cities[index]["name"] for index in order],
        "steps": steps,
    }
