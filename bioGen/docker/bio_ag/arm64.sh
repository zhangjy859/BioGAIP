#!/usr/bin/env bash
# The exported Conda build IDs and Intel runtime wheels only support x86-64.
# Resolve native builds for the application dependencies on Linux ARM64.
set -euo pipefail
cat <<'EOF'
name: bioGen
channels:
  - conda-forge
  - bioconda
  - nodefaults
dependencies:
  - python=3.11
  - pip
  - setuptools
  - wheel
  - coreutils
  - curl
  - ffmpeg
  - nextflow
  - openjdk=21
  - tesseract
  - tk
  - beautifulsoup4
  - boto
  - boto3
  - pysocks
  - tiktoken
  - regex
  - pydantic=2.11.7
  - pip:
EOF
awk '
  /^  - pip:/ { pip = 1; next }
  pip && /^      - / && !/^      - (intel-|mkl|tbb==|tcmlib==|triton==|umf==)/ { print }
  END { if (!pip) exit 1 }
' "$1"
