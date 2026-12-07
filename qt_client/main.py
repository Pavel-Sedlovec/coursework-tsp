"""Окно программы. Само ничего не считает — просит API."""

import math
import os
import sys

import requests
from PySide6.QtCore import Qt, QPointF, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# Тот же пример, что EXAMPLE в backend/app/tsp.py.
# Перебор: 20 + sqrt(2) ≈ 21.414. Ближайший сосед: 22.
EXAMPLE = [
    ("База", 0, 0),
    ("Цех", 1, 0),
    ("Склад", 10, 0),
    ("Порт", 10, 1),
    ("Офис", 1, 1),
]

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000")


class ApiError(Exception):
    pass


class Api:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")

    def _call(self, method, path, payload=None):
        try:
            response = requests.request(
                method, self.base_url + path, json=payload, timeout=60
            )
        except requests.RequestException as exc:
            raise ApiError(f"Нет связи с API ({self.base_url}). {exc}") from exc
        if response.status_code >= 400:
            detail = response.text
            try:
                body = response.json()
            except ValueError:
                body = None
            if isinstance(body, dict) and "detail" in body:
                detail = body["detail"]
            raise ApiError(str(detail))
        if not response.content:
            return None
        return response.json()

    def list_tasks(self):
        return self._call("GET", "/tasks")

    def get_task(self, task_id):
        return self._call("GET", f"/tasks/{task_id}")

    def create_task(self, name, cities):
        return self._call("POST", "/tasks", {"name": name, "cities": cities})

    def update_task(self, task_id, name, cities):
        return self._call("PUT", f"/tasks/{task_id}", {"name": name, "cities": cities})

    def delete_task(self, task_id):
        return self._call("DELETE", f"/tasks/{task_id}")

    def last_deleted(self):
        return self._call("GET", "/last-deleted")

    def restore(self):
        return self._call("POST", "/restore")

    def solve(self, algorithm, cities=None, task_id=None):
        payload = {"algorithm": algorithm}
        if cities is not None:
            payload["cities"] = cities
        if task_id is not None:
            payload["task_id"] = task_id
        return self._call("POST", "/solve", payload)

    def logs(self):
        return self._call("GET", "/logs")

    def stats(self):
        return self._call("GET", "/stats")


class LogDialog(QDialog):
    """Просто текст. Кнопка ещё раз забирает журнал с сервера."""

    def __init__(self, api, parent=None):
        super().__init__(parent)
        self.api = api
        self.setWindowTitle("Логи")
        self.resize(680, 440)
        layout = QVBoxLayout(self)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QFont("DejaVu Sans Mono", 10))
        layout.addWidget(self.text)
        button = QPushButton("Обновить")
        button.clicked.connect(self.reload)
        layout.addWidget(button)

    def reload(self):
        try:
            rows = self.api.logs()
        except ApiError as exc:
            self.text.setPlainText(str(exc))
            return
        if not rows:
            self.text.setPlainText("Пока пусто")
            return
        lines = [
            f"{row['created_at']}  {row['action']}  {row['message']}" for row in rows
        ]
        self.text.setPlainText("\n".join(lines))


# Подписи действий в журнале — для подписей на графике.
ACTION_TITLES = {
    "solve": "Решения",
    "create": "Создания",
    "update": "Обновления",
    "delete": "Удаления",
    "restore": "Восстановления",
}


class ActivityChart(QWidget):
    """График активности Matplotlib; холст и оси создаются один раз."""
    def __init__(self):
        super().__init__()
        self.bars = []
        self.figure = Figure(figsize=(6, 3), tight_layout=True)
        self.canvas = FigureCanvas(self.figure)
        self.axes = self.figure.add_subplot(111)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)
        self.setMinimumSize(380, 210)
        self.set_data([])

    def set_data(self, rows):
        self.bars = [(ACTION_TITLES.get(r["action"], r["action"]), int(r["count"])) for r in rows]
        self.axes.clear()
        self.axes.set_facecolor("#fffdf8")
        self.figure.set_facecolor("#fffdf8")
        if not self.bars:
            self.axes.text(.5, .5, "Пока нет данных в журнале", ha="center", va="center",
                           transform=self.axes.transAxes, color="#6f675e")
            self.axes.set_xticks([])
            self.axes.set_yticks([])
        else:
            labels, counts = zip(*self.bars)
            palette = ["#0e6b52", "#9a4d12", "#3b5bdb", "#8b5cf6", "#b45309", "#0f766e"]
            bars = self.axes.bar(labels, counts, color=[palette[i % len(palette)] for i in range(len(counts))])
            self.axes.bar_label(bars, padding=3)
            self.axes.set_ylabel("Количество")
            self.axes.tick_params(axis="x", labelrotation=20)
            self.axes.grid(axis="y", alpha=.2)
            self.axes.set_axisbelow(True)
        self.canvas.draw_idle()


class ActivityDialog(QDialog):
    """Окно с графиком активности по журналу."""

    def __init__(self, api, parent=None):
        super().__init__(parent)
        self.api = api
        self.setWindowTitle("Активность")
        self.resize(560, 380)
        layout = QVBoxLayout(self)
        hint = QLabel("Сколько раз каждое действие попадало в журнал (таблица logs).")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.chart = ActivityChart()
        layout.addWidget(self.chart, 1)
        button = QPushButton("Обновить")
        button.clicked.connect(self.reload)
        layout.addWidget(button)

    def reload(self):
        try:
            rows = self.api.stats()
        except ApiError as exc:
            QMessageBox.warning(self, "Активность", str(exc))
            self.chart.set_data([])
            return
        self.chart.set_data(rows or [])


class MapWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.cities = []
        self.order = []
        self.setMinimumSize(360, 360)

    def show_route(self, cities, order):
        self.cities = cities
        self.order = order or []
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#fffdf8"))
        if not self.cities:
            painter.setPen(QColor("#6f675e"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Добавь города")
            return

        xs = [city["x"] for city in self.cities]
        ys = [city["y"] for city in self.cities]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        if max_x - min_x < 1e-6:
            min_x -= 1
            max_x += 1
        if max_y - min_y < 1e-6:
            min_y -= 1
            max_y += 1

        pad = 48
        width = max(self.width(), 1)
        height = max(self.height(), 1)

        def to_screen(x, y):
            sx = pad + (x - min_x) / (max_x - min_x) * (width - 2 * pad)
            sy = height - pad - (y - min_y) / (max_y - min_y) * (height - 2 * pad)
            return sx, sy

        self._draw_grid(painter, min_x, max_x, min_y, max_y, to_screen)

        if self.order and all(0 <= index < len(self.cities) for index in self.order):
            painter.setPen(QPen(QColor("#9a4d12"), 2.4))
            points = [
                to_screen(self.cities[index]["x"], self.cities[index]["y"])
                for index in self.order
            ]
            for index, start in enumerate(points):
                end = points[(index + 1) % len(points)]
                painter.drawLine(QPointF(*start), QPointF(*end))

        visit = {city_index: step + 1 for step, city_index in enumerate(self.order)}
        for index, city in enumerate(self.cities):
            sx, sy = to_screen(city["x"], city["y"])
            if index == 0:
                painter.setPen(QPen(QColor("#0e6b52"), 2))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(QPointF(sx, sy), 16, 16)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#0e6b52"))
            painter.drawEllipse(QPointF(sx, sy), 11, 11)
            if index in visit:
                painter.setPen(QColor("#f3fff8"))
                painter.drawText(
                    int(sx - 10), int(sy - 10), 20, 20, Qt.AlignCenter, str(visit[index])
                )
            painter.setPen(QColor("#1e1a16"))
            painter.drawText(QPointF(sx + 14, sy - 10), city["name"])

    def _draw_grid(self, painter, min_x, max_x, min_y, max_y, to_screen):
        step = _grid_step(max(max_x - min_x, max_y - min_y))
        painter.setPen(QPen(QColor("#e3d9cc"), 1))
        x = _first_line(min_x, step)
        drawn = 0
        while x <= max_x + 1e-9 and drawn < 40:
            sx, top = to_screen(x, max_y)
            _, bottom = to_screen(x, min_y)
            painter.drawLine(QPointF(sx, top), QPointF(sx, bottom))
            x += step
            drawn += 1
        y = _first_line(min_y, step)
        drawn = 0
        while y <= max_y + 1e-9 and drawn < 40:
            left, sy = to_screen(min_x, y)
            right, _ = to_screen(max_x, y)
            painter.drawLine(QPointF(left, sy), QPointF(right, sy))
            y += step
            drawn += 1


def _grid_step(span):
    if span <= 0:
        return 1.0
    raw = span / 4
    if raw <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 5, 10):
        step = factor * power
        if raw <= step:
            return step
    return 10 * power


def _first_line(start, step):
    return math.floor(start / step) * step


class MainWindow(QMainWindow):
    def __init__(self, api):
        super().__init__()
        self.api = api
        self.task_id = None
        self.dirty = False
        self.log_dialog = None
        self.activity_dialog = None
        self.activity_chart = None
        self.activity_timer = QTimer(self)
        self.activity_timer.setInterval(2500)
        self.activity_timer.timeout.connect(self.refresh_activity_chart)
        self.setWindowTitle("Задача коммивояжёра")
        self.resize(1100, 720)
        self.setMinimumSize(900, 600)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        panel = QWidget()
        left = QVBoxLayout(panel)
        left.setContentsMargins(12, 12, 12, 12)
        scroll.setWidget(panel)

        title = QLabel("Задача коммивояжёра")
        title.setFont(QFont("DejaVu Sans", 16, QFont.Bold))
        left.addWidget(title)
        note = QLabel("Метки — города на плоскости. Считаем кратчайший замкнутый маршрут.")
        note.setWordWrap(True)
        left.addWidget(note)

        self.name_edit = QLineEdit("Пять меток")
        left.addWidget(QLabel("Название задания"))
        left.addWidget(self.name_edit)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Название", "X", "Y"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setMinimumHeight(180)
        self.table.itemChanged.connect(self._on_table_changed)
        left.addWidget(self.table)

        city_buttons = QHBoxLayout()
        for text, slot in (
            ("Добавить", self.add_city),
            ("Убрать", self.remove_city),
            ("Пример", self.load_example),
            ("Новое", self.new_task),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, fn=slot: fn())
            city_buttons.addWidget(button)
        left.addLayout(city_buttons)

        storage = QGroupBox("База")
        storage_layout = QVBoxLayout(storage)
        self.combo = QComboBox()
        storage_layout.addWidget(self.combo)
        row_a = QHBoxLayout()
        row_b = QHBoxLayout()
        for text, slot, row in (
            ("Обновить", self.refresh_tasks, row_a),
            ("Загрузить", self.load_selected, row_a),
            ("Сохранить", self.save_task, row_a),
            ("Удалить", self.delete_selected, row_b),
            ("Вернуть удаление", self.restore_last, row_b),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, fn=slot: fn())
            row.addWidget(button)
        storage_layout.addLayout(row_a)
        storage_layout.addLayout(row_b)
        self.last_label = QLabel("Последнее удаление: нет")
        self.last_label.setWordWrap(True)
        storage_layout.addWidget(self.last_label)
        left.addWidget(storage)

        algo = QGroupBox("Алгоритм")
        algo_layout = QVBoxLayout(algo)
        self.brute_radio = QRadioButton("Полный перебор")
        self.nearest_radio = QRadioButton("Ближайший сосед")
        self.brute_radio.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.brute_radio)
        group.addButton(self.nearest_radio)
        algo_layout.addWidget(self.brute_radio)
        algo_layout.addWidget(self.nearest_radio)
        hint = QLabel(
            "Старт — первая строка. Полный перебор проверяет все порядки "
            "и находит минимум. Сосед каждый раз идёт в ближайший город и может промахнуться."
        )
        hint.setWordWrap(True)
        algo_layout.addWidget(hint)
        solve_button = QPushButton("Решить")
        solve_button.setObjectName("primary")
        solve_button.clicked.connect(self.solve)
        algo_layout.addWidget(solve_button)
        extra_row = QHBoxLayout()
        logs_button = QPushButton("Логи")
        logs_button.clicked.connect(self.show_logs)
        extra_row.addWidget(logs_button)
        algo_layout.addLayout(extra_row)
        left.addWidget(algo)

        activity_box = QGroupBox("Диаграмма активности")
        activity_layout = QVBoxLayout(activity_box)
        self.activity_chart = ActivityChart()
        activity_layout.addWidget(self.activity_chart)
        left.addWidget(activity_box)
        left.addStretch(1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 12, 12, 12)
        self.distance_label = QLabel("Маршрут ещё не посчитан")
        self.distance_label.setWordWrap(True)
        font = self.distance_label.font()
        font.setPointSize(14)
        font.setBold(True)
        self.distance_label.setFont(font)
        right_layout.addWidget(self.distance_label)
        self.time_label = QLabel("Время расчёта: —")
        right_layout.addWidget(self.time_label)
        self.map = MapWidget()
        right_layout.addWidget(self.map, 1)
        self.explain = QTextEdit()
        self.explain.setReadOnly(True)
        self.explain.setMinimumHeight(140)
        self.explain.setMaximumHeight(220)
        self.explain.setPlaceholderText("Здесь появятся шаги алгоритма")
        right_layout.addWidget(self.explain)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(scroll)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([420, 680])
        self.setCentralWidget(splitter)

        self._fill_table(EXAMPLE)
        self.name_edit.setText("Пять меток")
        self.dirty = False
        self._draw_current(clear_route=True)
        self.refresh_tasks(quiet=True)
        self.refresh_activity_chart()
        self.activity_timer.start()

    def refresh_activity_chart(self):
        """Refresh the embedded chart from the server activity statistics."""
        try:
            rows = self.api.stats()
        except ApiError as exc:
            # Keep the last successful chart visible during temporary API outages.
            self.statusBar().showMessage(f"Не удалось обновить график активности: {exc}", 5000)
            return
        if self.activity_chart is not None:
            self.activity_chart.set_data(rows or [])

    def _on_table_changed(self, _item):
        self.dirty = True
        self._draw_current(clear_route=True)

    def _fill_table(self, rows):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for name, x, y in rows:
            self._append_row(name, x, y)
        self.table.blockSignals(False)

    def _append_row(self, name, x, y):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(str(name)))
        self.table.setItem(row, 1, QTableWidgetItem(_num(x)))
        self.table.setItem(row, 2, QTableWidgetItem(_num(y)))

    def _draw_current(self, clear_route):
        try:
            cities = self.read_cities()
        except ValueError:
            return
        self.map.show_route(cities, [] if clear_route else self.map.order)

    def read_cities(self):
        cities = []
        for row in range(self.table.rowCount()):
            name_item = self.table.item(row, 0)
            x_item = self.table.item(row, 1)
            y_item = self.table.item(row, 2)
            name = name_item.text().strip() if name_item else ""
            x_text = x_item.text() if x_item else ""
            y_text = y_item.text() if y_item else ""
            try:
                x = float(x_text.strip().replace(",", "."))
                y = float(y_text.strip().replace(",", "."))
            except ValueError as exc:
                raise ValueError(f"Строка {row + 1}: координаты должны быть числами") from exc
            if not math.isfinite(x) or not math.isfinite(y):
                raise ValueError(f"Строка {row + 1}: координаты должны быть обычными числами")
            cities.append({"name": name, "x": x, "y": y})
        return cities

    def add_city(self):
        number = self.table.rowCount() + 1
        self.table.blockSignals(True)
        self._append_row(f"Город {number}", 0, 0)
        self.table.blockSignals(False)
        self.dirty = True
        self._draw_current(clear_route=True)

    def remove_city(self):
        row = self.table.currentRow()
        if row < 0:
            self.statusBar().showMessage("Сначала выбери строку города")
            return
        self.table.removeRow(row)
        self.dirty = True
        self._draw_current(clear_route=True)

    def load_example(self):
        self._fill_table(EXAMPLE)
        self.name_edit.setText("Пять меток")
        self.task_id = None
        self.dirty = False
        self.distance_label.setText("Пример загружен. Нажми «Решить».")
        self.explain.clear()
        self._draw_current(clear_route=True)

    def new_task(self):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.blockSignals(False)
        self.name_edit.setText("Новый маршрут")
        self.task_id = None
        self.dirty = False
        self.map.show_route([], [])
        self.distance_label.setText("Маршрут ещё не посчитан")
        self.time_label.setText("Время расчёта: —")
        self.explain.clear()

    def refresh_tasks(self, keep_id=None, quiet=False):
        # Кнопка Qt присылает False. Настоящий id — только int, не bool.
        if type(keep_id) is not int:
            keep_id = self.task_id
        try:
            tasks = self.api.list_tasks()
            last = self.api.last_deleted()
        except ApiError as exc:
            self.statusBar().showMessage(str(exc))
            if not quiet:
                QMessageBox.warning(self, "База", str(exc))
            return
        self.combo.blockSignals(True)
        self.combo.clear()
        for task in tasks:
            label = f"{task['id']}. {task['name']} ({task['city_count']})"
            self.combo.addItem(label, task["id"])
        if keep_id is not None:
            index = self.combo.findData(keep_id)
            if index >= 0:
                self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)
        if last:
            self.last_label.setText(
                f"Последнее удаление: {last['name']} ({last['deleted_at']})"
            )
        else:
            self.last_label.setText("Последнее удаление: нет")
        self.statusBar().showMessage(f"В базе заданий: {len(tasks)}")

    def load_selected(self):
        task_id = self.combo.currentData()
        if task_id is None:
            self.statusBar().showMessage("Список пуст")
            return
        try:
            task = self.api.get_task(task_id)
        except ApiError as exc:
            QMessageBox.warning(self, "База", str(exc))
            return
        self._apply_task(task)
        self.statusBar().showMessage(f"Загружено «{task['name']}»")

    def _apply_task(self, task):
        rows = [(city["name"], city["x"], city["y"]) for city in task["cities"]]
        self._fill_table(rows)
        self.name_edit.setText(task["name"])
        self.task_id = task["id"]
        self.dirty = False
        solution = task.get("solution")
        if solution:
            self.distance_label.setText(
                f"{solution.get('algorithm_title', solution['algorithm'])}: "
                f"{solution['distance']:.3f}"
            )
            elapsed = solution.get("elapsed_seconds")
            self.time_label.setText(f"Время расчёта: {elapsed:.6f} с" if elapsed is not None else "Время расчёта: —")
            self.explain.setPlainText("\n".join(solution.get("steps") or []))
            self.map.show_route(task["cities"], solution.get("order") or [])
        else:
            self.distance_label.setText("Сохранённого маршрута нет")
            self.time_label.setText("Время расчёта: —")
            self.explain.clear()
            self.map.show_route(task["cities"], [])

    def save_task(self):
        try:
            cities = self.read_cities()
        except ValueError as exc:
            QMessageBox.warning(self, "Города", str(exc))
            return
        name = self.name_edit.text().strip()
        try:
            if self.task_id is None:
                task = self.api.create_task(name, cities)
                verb = "Создано"
            else:
                task = self.api.update_task(self.task_id, name, cities)
                verb = "Обновлено"
        except ApiError as exc:
            QMessageBox.warning(self, "База", str(exc))
            return
        self.task_id = task["id"]
        self.dirty = False
        self.refresh_tasks(keep_id=task["id"], quiet=True)
        self.statusBar().showMessage(f"{verb}: «{task['name']}», id={task['id']}")
        self.refresh_activity_chart()

    def delete_selected(self):
        task_id = self.combo.currentData()
        if task_id is None:
            self.statusBar().showMessage("Нечего удалять")
            return
        name = self.combo.currentText()
        answer = QMessageBox.question(self, "Удаление", f"Удалить {name}?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.api.delete_task(task_id)
        except ApiError as exc:
            QMessageBox.warning(self, "База", str(exc))
            return
        if self.task_id == task_id:
            self.task_id = None
        self.refresh_tasks(keep_id=None, quiet=True)
        self.statusBar().showMessage("Удалено. Метки на экране остались, их можно вернуть из базы.")
        self.refresh_activity_chart()

    def restore_last(self):
        try:
            task = self.api.restore()
        except ApiError as exc:
            QMessageBox.warning(self, "База", str(exc))
            return
        self.refresh_tasks(keep_id=task["id"], quiet=True)
        self._apply_task(task)
        self.statusBar().showMessage(f"Восстановлено «{task['name']}», новый id={task['id']}")
        self.refresh_activity_chart()

    def solve(self):
        try:
            cities = self.read_cities()
        except ValueError as exc:
            QMessageBox.warning(self, "Города", str(exc))
            return
        algorithm = "brute" if self.brute_radio.isChecked() else "nearest"
        task_id = self.task_id if self.task_id is not None and not self.dirty else None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = self.api.solve(algorithm, cities=cities, task_id=task_id)
        except ApiError as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Расчёт", str(exc))
            return
        QApplication.restoreOverrideCursor()
        self.distance_label.setText(f"{result['algorithm_title']}: {result['distance']:.3f}")
        self.time_label.setText(f"Время расчёта: {result.get('elapsed_seconds', 0):.6f} с")
        self.explain.setPlainText("\n".join(result["steps"]))
        self.map.show_route(cities, result["order"])
        if task_id is None and self.dirty and self.task_id is not None:
            self.statusBar().showMessage("Посчитано по таблице. В базу не записал: сначала нажми «Сохранить».")
        elif task_id is None:
            self.statusBar().showMessage("Посчитано. Чтобы маршрут лежал в базе, сначала сохрани задание и реши ещё раз.")
        else:
            self.statusBar().showMessage("Посчитано и записано в базу.")
        self.refresh_activity_chart()

    def show_logs(self):
        if self.log_dialog is None:
            self.log_dialog = LogDialog(self.api, self)
        self.log_dialog.reload()
        self.log_dialog.show()
        self.log_dialog.raise_()
        self.log_dialog.activateWindow()



def _num(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("DejaVu Sans", 10))
    app.setStyleSheet(
        """
        QMainWindow, QDialog, QWidget { background: #f4f1ea; color: #1e1a16; }
        QLabel { background: transparent; }
        QGroupBox {
            border: 1px solid #e3d9cc;
            border-radius: 8px;
            margin-top: 12px;
            font-weight: 600;
            background: #f4f1ea;
        }
        QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
        QPushButton {
            background: #fffdf8;
            border: 1px solid #e3d9cc;
            border-radius: 6px;
            padding: 6px 10px;
            min-height: 28px;
        }
        QPushButton#primary { background: #0e6b52; color: #f3fff8; border: none; }
        QLineEdit, QTableWidget, QComboBox, QTextEdit, QPlainTextEdit {
            background: #fffdf8;
            border: 1px solid #e3d9cc;
            border-radius: 6px;
        }
        QTableWidget::item:selected { background: #d7ebe3; color: #1e1a16; }
        """
    )
    window = MainWindow(Api(API_URL))
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
