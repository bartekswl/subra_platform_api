FROM python:3.13-slim
WORKDIR /srv/platform
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini LICENSE ./
COPY app ./app
COPY design/blazeaudit ./design/blazeaudit
USER 10001:10001
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "8000", "--forwarded-allow-ips", "127.0.0.1", "--no-access-log"]
