#!/usr/bin/env bash
# Build the notebook image with Podman and import it into k3s' containerd.
# Run it on the k3s VM before deploy.sh. Change the tag here and in helm/values.yaml together.
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=docker.io/library/jupyter-portal-notebook:5.5.1-1
podman build --format docker -t "${IMAGE}" image
podman save --format docker-archive "${IMAGE}" | sudo "$(command -v k3s)" ctr images import -
