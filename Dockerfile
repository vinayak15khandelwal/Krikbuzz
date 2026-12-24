FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 KRK_DB=/data/live.sqlite
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY auth.py commentary.py engagement.py facts.py provider.py cricket.py main.py predictions.py promote.py realtime.py store.py ./
COPY web ./web
RUN mkdir -p /data
CMD ["sh", "-c", "exec python -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --ws websockets --no-access-log"]
