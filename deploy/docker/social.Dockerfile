FROM python:3.12.12-slim@sha256:42f1689d6d6b906c7e829f9d9ec38491550344ac9adc01e464ff9a08df1ffb48
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd -g 10001 lantern && useradd -u 10001 -g lantern -M lantern
COPY deploy/docker/social_gateway.py /app/social_gateway.py
COPY backend/src/lantern/domain /app/lantern/domain
RUN chown -R 10001:10001 /app
USER 10001:10001
HEALTHCHECK --interval=20s --timeout=3s --retries=3 CMD python -c "import socket,os; socket.create_connection(('127.0.0.1',3128 if os.getenv('SOCIAL_MODE')=='proxy' else 8000),2).close()"
CMD ["python", "/app/social_gateway.py"]
