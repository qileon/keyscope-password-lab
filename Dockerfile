FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY app.py engine.py ./
COPY web/ ./web/

USER 65532:65532
EXPOSE 8765
CMD ["python", "app.py", "--no-browser", "--host", "0.0.0.0", "--port", "8765"]
