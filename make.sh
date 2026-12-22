#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

python3 prepare.py docker
model=bioGen/docker/bio_ag/onnx.tar.gz
if [[ ! -f $model ]]; then
    curl -fL --retry 3 https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz -o "$model.part"
    mv "$model.part" "$model"
fi
echo "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3  $model" | sha256sum -c -

build_image() {
    local image=$1 context=$2 archive="${1}_latest.tar.gz"
    docker build --build-arg "CONDA_SOURCE=$3" -t "$image:latest" "bioGen/docker/$context"
    docker save "$image:latest" | gzip > "$archive.part"
    mv "$archive.part" "$archive"
}

build_image bioag bio_ag "${BIOAG_CONDA_SOURCE:-builder}"
build_image bioworker bioWorker "${BIOWORKER_CONDA_SOURCE:-builder}"
