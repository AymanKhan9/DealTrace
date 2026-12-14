#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
mkdir -p .cache/store
name="dealtrace-$(pwd | sha256sum | cut -c1-10)"
if [ "${1:-}" = stop ]; then docker stop "$name"; exit; fi
if ! docker container inspect "$name" >/dev/null 2>&1; then
  (umask 077; test -s .cache/token || openssl rand -hex 32 > .cache/token)
  docker run -d --user "$(id -u):$(id -g)" --name "$name" \
    -p 127.0.0.1:17687:7687 -p 127.0.0.1:19090:9090 \
    -v "$PWD/.cache/store:/data" -v "$PWD/.cache/token:/run/secrets/auth-token:ro" \
    -e RUST_MIN_STACK=33554432 -e GRAPH_DATA_CACHE_DIR=/tmp/graph-cache -e CLOUD_PROVIDER=local -e LOCAL_PATH=/data -e GRAPH_NAMESPACE=default -e GRAPH_ID=default \
    -e GRAPH_CELL_ID=cell-0 -e GRAPH_CELLS=cell-0 -e GRAPH_NODE_ID=node-0 \
    -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:17687 -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:17687 \
    -e GRAPH_AUTH_TOKEN_FILE=/run/secrets/auth-token -e GRAPH_ALLOW_PLAINTEXT=true \
    ghcr.io/hydra-db/hydradb@sha256:6edb164cfe06015443bbc67003c68ee5e04e42b2d4f088779867ff1654b9bc0b
else
  docker start "$name"
fi
for i in {1..90}; do
  if curl -fs http://127.0.0.1:19090/readyz; then exit 0; fi
  sleep 1
done
docker logs "$name" --tail 8
exit 1
