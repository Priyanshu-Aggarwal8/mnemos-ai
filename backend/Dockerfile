FROM python:3.12-slim

WORKDIR /app

ARG INSTALL_LOCAL_EMBEDDINGS=false

COPY requirements-core.txt requirements-local-embeddings.txt ./

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements-core.txt && \
    if [ "$INSTALL_LOCAL_EMBEDDINGS" = "true" ]; then \
      pip install --no-cache-dir -r requirements-local-embeddings.txt; \
    fi

COPY . .

EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
