# Notebook image + drivers for WarehousePG (PostgreSQL protocol) and MinIO (S3).
# The base tag must match the hub's JupyterHub version (5.5.x).
FROM quay.io/jupyter/scipy-notebook:hub-5.5.1
RUN pip install --no-cache-dir psycopg2-binary==2.9.13 boto3==1.45.8 \
    && python -c "import psycopg2, boto3, sqlalchemy, pandas"
