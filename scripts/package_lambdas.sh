#!/bin/bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE_ROOT="$(cd "${REPO_ROOT}/.." && pwd)"
BUILD_ROOT="${REPO_ROOT}/build"
DEPS_DIR="${BUILD_ROOT}/runtime-deps"
DIST_DIR="${REPO_ROOT}/dist"
TMP_REQ="${BUILD_ROOT}/requirements.runtime.txt"
CONSTRAINTS_FILE="${BUILD_ROOT}/constraints.txt"
DOCKER_IMAGE="${DOCKER_IMAGE:-public.ecr.aws/sam/build-python3.11:latest-arm64}"

rm -rf "${BUILD_ROOT}"
mkdir -p "${DEPS_DIR}" "${DIST_DIR}"
rm -f "${DIST_DIR}/router-lambda.zip" "${DIST_DIR}/worker-lambda.zip"

grep -Ev '^\s*($|#|-e ../ominsights-shared|aws-cdk-lib|constructs|pytest)' \
  "${REPO_ROOT}/requirements.txt" > "${TMP_REQ}"

cat > "${CONSTRAINTS_FILE}" <<'EOF'
PyMuPDF==1.25.5
numpy==2.2.6
EOF

docker run --rm --platform linux/arm64 \
  -u "$(id -u):$(id -g)" \
  -e HOME=/tmp \
  -e PIP_DISABLE_PIP_VERSION_CHECK=1 \
  -v "${WORKSPACE_ROOT}:/workspace" \
  -w /workspace/om-insights-file-processing \
  "${DOCKER_IMAGE}" \
  /bin/bash -lc "
    python -m pip install --quiet --only-binary=:all: \
      --constraint /workspace/om-insights-file-processing/build/constraints.txt \
      --target /workspace/om-insights-file-processing/build/runtime-deps \
      -r /workspace/om-insights-file-processing/build/requirements.runtime.txt
  "

cp -R "${WORKSPACE_ROOT}/ominsights-shared/shared_layer" "${DEPS_DIR}/"

for lambda_name in router worker; do
  PACKAGE_DIR="${BUILD_ROOT}/${lambda_name}"
  mkdir -p "${PACKAGE_DIR}"
  cp -R "${DEPS_DIR}/." "${PACKAGE_DIR}/"
  cp -R "${REPO_ROOT}/file_processor" "${PACKAGE_DIR}/"

  find "${PACKAGE_DIR}" -type d -name "__pycache__" -prune -exec rm -rf {} +
  find "${PACKAGE_DIR}" -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete

  (cd "${PACKAGE_DIR}" && zip -qr "${DIST_DIR}/${lambda_name}-lambda.zip" .)
done
