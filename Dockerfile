FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 READER_DATA=/data HOME=/data PADDLE_PDX_CACHE_HOME=/data/models
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml requirements.lock /app/
COPY src /app/src
COPY scripts /app/scripts
RUN pip install -r requirements.lock && pip install --no-deps .
RUN useradd --uid 10001 --create-home reader && mkdir /data && chown reader:reader /data
USER reader
EXPOSE 8000
CMD ["uvicorn", "reader.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
