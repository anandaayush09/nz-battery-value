# Engines compared on one machine. Separate from the study image: Spark needs Java.
FROM python:3.12-slim@sha256:78387bc3881b8273120a12ebe6c1ab22b018ccc2c9adf565ae1ac9b536e184ea

RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jre-headless \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir \
    duckdb==2.0.1 numpy==2.5.5 pandas==3.1.2 polars==2.2.0 \
    py4j==0.10.9.9 pyarrow==26.0.1 pyspark==4.3.0
COPY query.py /bench/query.py
