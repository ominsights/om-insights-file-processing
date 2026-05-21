#!/bin/bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE_TAG="${1:?usage: scripts/build_lambda_image.sh <image-name:tag>}"

DOCKER_BIN="${DOCKER:-docker}"
DOCKERFILE_PATH="${DOCKERFILE_PATH:-Dockerfile}"
DOCKER_CONTEXT="${DOCKER_CONTEXT:-.}"
OMINSIGHTS_SHARED_VERSION="${OMINSIGHTS_SHARED_VERSION:-0.6.7}"

resolve_pip_index_url() {
  if [[ -n "${PIP_INDEX_URL:-}" ]]; then
    printf '%s' "${PIP_INDEX_URL}"
    return
  fi
  if [[ -n "${PIP_EXTRA_INDEX_URL:-}" ]]; then
    printf '%s' "${PIP_EXTRA_INDEX_URL}"
    return
  fi
  python3 -m pip config get global.index-url 2>/dev/null || true
}

if ! command -v "${DOCKER_BIN}" >/dev/null 2>&1; then
  echo "Docker CLI is required to build the File Processing image but was not found on PATH." >&2
  exit 1
fi

if ! "${DOCKER_BIN}" info >/dev/null 2>&1; then
  cat >&2 <<'EOF'
Docker is installed but the daemon is not reachable.

Start Docker Desktop or your Docker daemon, then rerun:
  make docker-build
EOF
  exit 1
fi

PIP_INDEX_SECRET_ARGS=()
if [[ -n "${PIP_INDEX_URL_SECRET_FILE:-}" ]]; then
  PIP_INDEX_SECRET_ARGS=(--secret "id=pip_index_url,src=${PIP_INDEX_URL_SECRET_FILE}")
else
  PIP_INDEX="$(resolve_pip_index_url)"
  if [[ -z "${PIP_INDEX}" ]]; then
    cat >&2 <<'EOF'
Missing CodeArtifact pip index.

Run:
  make setup-codeartifact

or export PIP_INDEX_URL / PIP_INDEX_URL_SECRET_FILE before building the image.
EOF
    exit 1
  fi

  PIP_INDEX_SECRET_FILE="$(mktemp)"
  trap 'rm -f "${PIP_INDEX_SECRET_FILE}"' EXIT
  chmod 600 "${PIP_INDEX_SECRET_FILE}"
  printf '%s' "${PIP_INDEX}" > "${PIP_INDEX_SECRET_FILE}"
  PIP_INDEX_SECRET_ARGS=(--secret "id=pip_index_url,src=${PIP_INDEX_SECRET_FILE}")
fi

cd "${REPO_ROOT}"
"${DOCKER_BIN}" build --platform linux/amd64 \
  -f "${DOCKERFILE_PATH}" \
  --build-arg "OMINSIGHTS_SHARED_VERSION=${OMINSIGHTS_SHARED_VERSION}" \
  "${PIP_INDEX_SECRET_ARGS[@]}" \
  -t "${IMAGE_TAG}" \
  "${DOCKER_CONTEXT}"
