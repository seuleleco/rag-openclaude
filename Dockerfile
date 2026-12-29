FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FASTMCP_HOME=/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py schema.sql ./

RUN useradd --create-home app && mkdir -p /data && chown app:app /data

USER app

EXPOSE 8000

CMD ["python", "server.py"]
