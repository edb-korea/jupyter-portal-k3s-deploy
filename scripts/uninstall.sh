#!/usr/bin/env bash
# Remove the Jupyter portal.
#   ./scripts/uninstall.sh           stop everything, keep accounts and users' files (PVCs)
#   ./scripts/uninstall.sh --purge   delete the namespace including ALL users' files
set -euo pipefail
NS=jupyter
if [ "${1:-}" = "--purge" ]; then
  read -r -p "This deletes all accounts and notebooks. Type '${NS}' to confirm: " answer
  [ "${answer}" = "${NS}" ] || { echo "Aborted."; exit 1; }
  helm -n "${NS}" uninstall jupyterhub --ignore-not-found
  kubectl delete namespace "${NS}"
else
  helm -n "${NS}" uninstall jupyterhub
  kubectl -n "${NS}" delete pod -l component=singleuser-server --ignore-not-found
  kubectl -n "${NS}" delete ingress/jupyter-http-redirect middleware.traefik.io/redirect-https --ignore-not-found
  echo "Removed. PVCs and the admin Secret were kept."
fi
