#!/usr/bin/env bash
# Store the accounts the notebooks use for WarehousePG and MinIO in the Secret jupyter-datasources.
# Asks for each value unless PG_USER, PG_PASSWORD, S3_ACCESS_KEY, S3_SECRET_KEY are set.
# Running containers keep the old values until they are requested again.
set -euo pipefail
NS=jupyter
ask() { [ -n "${!1:-}" ] || { read -r -s -p "$2: " "$1"; echo; }; }
ask PG_USER "WarehousePG user"
ask PG_PASSWORD "WarehousePG password"
ask S3_ACCESS_KEY "MinIO access key"
ask S3_SECRET_KEY "MinIO secret key"
kubectl create namespace "${NS}" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
printf 'pg_user=%s\npg_password=%s\ns3_access_key=%s\ns3_secret_key=%s\n' \
  "${PG_USER}" "${PG_PASSWORD}" "${S3_ACCESS_KEY}" "${S3_SECRET_KEY}" \
  | kubectl -n "${NS}" create secret generic jupyter-datasources --from-env-file=/dev/stdin --dry-run=client -o yaml \
  | kubectl apply -f -
