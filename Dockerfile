FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-linux.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements-linux.lock && pip check
COPY . .
RUN useradd --create-home trace && mkdir -p /app/.data && chown trace:trace /app/.data
USER trace
CMD ["python","-m","uvicorn","traceap.api:app","--host","0.0.0.0","--port","8000"]
