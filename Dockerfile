# UNTESTED: Docker is not installed on the build machine.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY frontend ./frontend
ENV SEI_HOST=0.0.0.0 SEI_CORS_ORIGINS=http://localhost:5112,http://127.0.0.1:5112
EXPOSE 8112 5112
# API on 8112; static frontend on 5112.
CMD ["sh", "-c", "python -m backend.cli init; python -m http.server 5112 --directory frontend --bind 0.0.0.0 & exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8112"]
