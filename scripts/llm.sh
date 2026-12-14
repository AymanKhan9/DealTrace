#!/usr/bin/env bash
# Optional local model for a second-stage generative comparison. Linux x86_64.
set -eu
cd "$(dirname "$0")/.."
mkdir -p .cache
ensure_download() {
  if [ ! -f "$1" ]; then
    curl -fsSL --retry 3 "$2" -o "$1.part"
    mv "$1.part" "$1"
  fi
  echo "$3  $1" | sha256sum --check
}
ensure_download .cache/llama.tar.gz https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-ubuntu-x64.tar.gz 9dfd06783e12d2d03db426fa77497f380acea847b8b3ce1c24b9d6b11b401e9b
ensure_download .cache/qwen.gguf https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db
mkdir -p .cache/llama
tar xzf .cache/llama.tar.gz -C .cache/llama --strip-components=1
export LD_LIBRARY_PATH="$PWD/.cache/llama"
exec .cache/llama/llama-server --model .cache/qwen.gguf --alias dealtrace-qwen --host 127.0.0.1 --port 18732 --ctx-size 6144 --parallel 1 --threads 3 --threads-batch 3 --no-webui
