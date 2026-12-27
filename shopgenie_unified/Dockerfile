FROM python:3.11-slim
WORKDIR /srv/shopgenie
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY . .
ENV SHOPGENIE_CLOUD=1 DJANGO_DEBUG=False REQUIRE_PRIVATE_MEDIA=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
USER 10001
CMD ["sh", "-ec", "python manage.py check --deploy --fail-level ERROR && exec gunicorn shopgenie.wsgi:application --workers 1 --threads 3 --timeout 90 --bind 0.0.0.0:$PORT"]
