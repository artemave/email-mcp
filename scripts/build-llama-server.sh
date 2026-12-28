#!/bin/sh
# Builds llama-server from a pinned llama.cpp release into the given directory (default data/llama.cpp).
# Set GGML_VULKAN=OFF to build without the Vulkan GPU backend. Further arguments go to cmake.
set -eu
TAG=b13548
DIR="${1:-$(dirname "$0")/../data/llama.cpp}"
if [ $# -gt 0 ]; then shift; fi
if [ ! -d "$DIR/.git" ]; then
  git clone --depth 1 --branch "$TAG" https://github.com/ggml-org/llama.cpp.git "$DIR"
fi
git -C "$DIR" fetch --depth 1 origin tag "$TAG"
git -C "$DIR" checkout --quiet "$TAG"
cmake -S "$DIR" -B "$DIR/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DGGML_VULKAN="${GGML_VULKAN:-ON}" -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF "$@"
cmake --build "$DIR/build" --target llama-server
echo "Built $DIR/build/bin/llama-server"
