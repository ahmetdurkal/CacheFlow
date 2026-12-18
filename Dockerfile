FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CACHEFLOW_BIND=0.0.0.0 \
    CACHEFLOW_PORT=6380 \
    CACHEFLOW_AOF=/data/cacheflow.aof
WORKDIR /app
RUN mkdir -p /data && chown 10001:10001 /data
COPY src/cacheflow/ ./cacheflow/
USER 10001:10001
EXPOSE 6380
STOPSIGNAL SIGINT
HEALTHCHECK --interval=5s --timeout=3s --start-period=3s --retries=5 \
    CMD ["python", "-m", "cacheflow.healthcheck"]
CMD ["python", "-m", "cacheflow.server"]
