FROM python:3.12-slim
WORKDIR /app
COPY *.py sample.csv ./
ENV HOST=0.0.0.0 DB=/data/gold.db PYTHONDONTWRITEBYTECODE=1
RUN mkdir /data && chown 10001 /data
USER 10001
CMD ["python","server.py"]
