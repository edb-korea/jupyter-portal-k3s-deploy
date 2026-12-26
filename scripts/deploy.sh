#!/usr/bin/env bash
# Install or update the Jupyter portal (JupyterHub) on k3s. Safe to re-run.
#
#   ./scripts/build-image.sh       # once, and after changing image/Dockerfile
#   ./scripts/set-datasources.sh   # once: WarehousePG / MinIO accounts
#   ./scripts/deploy.sh [extra helm options]
#
# Settings (environment variables):
#   PORTAL_ADMIN_PASSWORD  initial password of "admin" (min 10 chars; generated if unset).
#                          Only used when the account is first created.
#   HELM_TIMEOUT           default 20m (the first run pulls the notebook image)
set -euo pipefail
cd "$(dirname "$0")/.."

NS=jupyter
CHART_VERSION=4.5.0

kubectl create namespace "${NS}" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
if ! kubectl -n "${NS}" get secret jupyter-portal-admin >/dev/null 2>&1; then
  password="${PORTAL_ADMIN_PASSWORD:-$(openssl rand -hex 12)}"
  [ "${#password}" -ge 10 ] || { echo "PORTAL_ADMIN_PASSWORD must be at least 10 characters." >&2; exit 1; }
  printf '%s' "${password}" \
    | kubectl -n "${NS}" create secret generic jupyter-portal-admin --from-file=password=/dev/stdin
fi

LOCAL_VALUES=()
if [ -f helm/values.local.yaml ]; then
  LOCAL_VALUES=(--values helm/values.local.yaml)
else
  echo "helm/values.local.yaml not found: using the example data source addresses (see README)." >&2
fi

helm upgrade --install jupyterhub jupyterhub --repo https://hub.jupyter.org/helm-chart/ \
  --version "${CHART_VERSION}" --namespace "${NS}" --values helm/values.yaml "${LOCAL_VALUES[@]}" \
  --set-file hub.extraFiles.home.stringData=templates/home.html \
  --timeout "${HELM_TIMEOUT:-20m}" --wait "$@" >/dev/null
kubectl apply -f manifests/http-redirect.yaml
kubectl -n "${NS}" get pods

cat <<EOT

Portal : https://<server address>/jupyter   (self-signed certificate warning)
Admin  : admin / kubectl -n ${NS} get secret jupyter-portal-admin -o jsonpath='{.data.password}' | base64 -d
Test   : ./scripts/e2e_test.py
EOT
