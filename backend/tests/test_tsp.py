import math

import pytest

from app.tsp import EXAMPLE, solve


def test_two_cities_there_and_back():
    result = solve(
        [{"name": "A", "x": 0, "y": 0}, {"name": "B", "x": 3, "y": 4}],
        "brute",
    )
    assert result["distance"] == pytest.approx(10)
    assert result["order"] == [0, 1]


def test_square_both_algorithms_are_optimal():
    cities = [
        {"name": "A", "x": 0, "y": 0},
        {"name": "B", "x": 1, "y": 0},
        {"name": "C", "x": 1, "y": 1},
        {"name": "D", "x": 0, "y": 1},
    ]
    brute = solve(cities, "brute")
    nearest = solve(cities, "nearest")
    assert brute["distance"] == pytest.approx(4)
    assert nearest["distance"] == pytest.approx(4)
    assert brute["order"][0] == 0
    assert nearest["order"] == [0, 1, 2, 3]


def test_nearest_is_worse_on_example():
    brute = solve(EXAMPLE, "brute")
    nearest = solve(EXAMPLE, "nearest")
    assert brute["order"] == [0, 1, 2, 3, 4]
    assert nearest["order"] == [0, 1, 4, 3, 2]
    assert brute["distance"] == pytest.approx(20 + math.sqrt(2))
    assert nearest["distance"] == pytest.approx(22)
    assert nearest["distance"] > brute["distance"]
    assert "24" in brute["steps"][1]


def test_brute_refuses_eleven_cities():
    cities = [{"name": str(i), "x": float(i), "y": 0} for i in range(11)]
    with pytest.raises(ValueError, match="10"):
        solve(cities, "brute")
    nearest = solve(cities, "nearest")
    assert len(nearest["order"]) == 11


def test_bad_input():
    with pytest.raises(ValueError):
        solve([{"name": "A", "x": 0, "y": 0}], "brute")
    with pytest.raises(ValueError, match="Имена"):
        solve(
            [{"name": "A", "x": 0, "y": 0}, {"name": " A ", "x": 1, "y": 1}],
            "nearest",
        )
    with pytest.raises(ValueError, match="brute или nearest"):
        solve(EXAMPLE, "genetic")
