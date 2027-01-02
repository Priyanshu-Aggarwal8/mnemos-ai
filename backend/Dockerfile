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

RUN tr -d '\r' < /app/start.sh > /app/start.unix.sh && mv /app/start.unix.sh /app/start.sh && chmod +x /app/start.sh

EXPOSE 8080

CMD ["/app/start.sh"]
