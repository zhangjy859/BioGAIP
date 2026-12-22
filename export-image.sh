#!/usr/bin/env bash
set -euo pipefail

source_name=${1:?Specify an image tag or a Docker tar file}
prefix=${2:?Specify an output prefix}
case ${IMAGE_COMPRESSION:-gzip} in
    gzip)
        archive=$prefix.tar.gz
        compressor=(gzip -6 -n)
        if command -v pigz >/dev/null; then
            compressor=(pigz -6 -n -p 4)
        fi
        ;;
    zstd)
        archive=$prefix.tar.zst
        compressor=(zstd -12 -T3 -q -c)
        ;;
    *) echo "IMAGE_COMPRESSION must be gzip or zstd" >&2; exit 2 ;;
esac

part=$(mktemp "$archive.part.XXXXXXXX")
trap 'rm -f -- "$part" "$part.sha256"' EXIT
compress_image() {
    if [[ $source_name == *.tar && -f $source_name ]]; then
        "${compressor[@]}" < "$source_name"
    else
        docker save "$source_name" | "${compressor[@]}"
    fi
}

# Hash the outgoing bytes without reading the whole archive back over WSL.
digest=$(compress_image | tee "$part" | sha256sum)
printf '%s  %s\n' "${digest%% *}" "${archive##*/}" > "$part.sha256"
mv -f -- "$part" "$archive"
mv -f -- "$part.sha256" "$archive.sha256"
echo "Exported $archive"
