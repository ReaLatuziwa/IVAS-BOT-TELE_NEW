FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p data

# .env dibaca dari ENV runtime (lihat docker-compose) ATAU file .env yang di-mount.
CMD ["python", "bot.py"]