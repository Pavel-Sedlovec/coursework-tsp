# Задача коммивояжёра

Учебный разбор NP-задачи: кратчайший замкнутый маршрут по меткам на плоскости.




cd ~/coursework-tsp && \
git add backend/app/__init__.py backend/app/db.py backend/app/main.py backend/app/tsp.py && \
git commit -m "бэкенд: реализация алгоритма, работа с БД и эндпоинты FastAPI" && \
git add backend/tests/test_api.py backend/tests/test_tsp.py backend/pytest.ini && \
git commit -m "тесты: API и алгоритмы TSP" && \
git add backend/Dockerfile backend/.dockerignore backend/requirements.txt && \
git commit -m "Docker-образ и зависимости" && \
git add qt_client/main.py qt_client/Dockerfile qt_client/.dockerignore qt_client/requirements.txt && \
git commit -m "Qt-клиент" && \
git add docker-compose.yml .gitignore README.md && \
git commit -m "docker-compose и документация"