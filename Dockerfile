FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

RUN useradd --create-home --uid 1000 app

COPY --chown=app:app . .

# collectstatic necesita settings de producción; se usan valores de build
# que Compose sobrescribe en runtime.
ARG SECRET_KEY=build-only-secret-key-for-collectstatic-0001
ARG LOCKER_CODE_KEY=MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=
ENV SECRET_KEY=$SECRET_KEY \
    LOCKER_CODE_KEY=$LOCKER_CODE_KEY \
    DEBUG=False \
    SECURE_SSL_REDIRECT=False \
    SESSION_COOKIE_SECURE=False \
    CSRF_COOKIE_SECURE=False \
    ALLOWED_HOSTS=localhost \
    DATABASE_URL=sqlite:////tmp/build.sqlite3

RUN mkdir -p /app/staticfiles \
    && python manage.py collectstatic --noinput

USER app

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-", "--error-logfile", "-"]
