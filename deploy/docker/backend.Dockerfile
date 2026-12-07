FROM python:3.12.12-slim@sha256:42f1689d6d6b906c7e829f9d9ec38491550344ac9adc01e464ff9a08df1ffb48
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.lock /app/requirements.lock
RUN pip install --require-hashes -r requirements.lock && groupadd -g 10001 lantern && useradd -u 10001 -g lantern -M lantern
COPY --chown=10001:10001 backend /app/backend
COPY --chown=10001:10001 scripts /app/scripts
ENV PYTHONPATH=/app/backend/src
USER 10001:10001
CMD ["uvicorn", "lantern.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
