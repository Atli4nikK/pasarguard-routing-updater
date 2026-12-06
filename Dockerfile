FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY panel/routing_updater.py panel/container_runner.py /app/
COPY LICENSE NOTICE /app/
ENTRYPOINT ["python", "/app/container_runner.py"]
CMD ["check"]
