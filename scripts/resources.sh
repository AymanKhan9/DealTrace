#!/usr/bin/env bash
# Keep evaluation and generation inside a single, bounded scope.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .cache
root=${DEALTRACE_ROOT:-$PWD}
suffix=$(printf '%s\n' "$root" | sha256sum | cut -c1-10)
benchmark="dealtrace-v2-$suffix"
demo="dealtrace-$suffix"
temporal="dealtrace-v4-$suffix"

require_headroom() {
    local available
    available=$(awk '/^MemAvailable:/ {print int($2/1024)}' /proc/meminfo)
    if (( available < $1 )); then
        echo "DealTrace needs $1 MiB available before starting $2. Found $available MiB. Checkpoints are unchanged." >&2
        exit 75
    fi
}

running() {
    [[ $(docker inspect --format '{{.State.Running}}' "$1" 2>/dev/null || true) == true ]]
}

require_stopped() {
    if running "$1"; then
        echo "$1 is running. Close its clients and use make $2 before continuing." >&2
        exit 75
    fi
}

release_node() {
    if [[ -f ${DEALTRACE_NODE_LEASE:-} ]]; then
        local owner
        owner=$(cat "$DEALTRACE_NODE_LEASE")
        [[ "$owner" == "$demo" || "$owner" == "$benchmark" || "$owner" == "$temporal" ]] || return 1
        if running "$owner"; then
            docker stop --timeout 90 "$owner" || return 1
        fi
        rm -f "$DEALTRACE_NODE_LEASE"
    fi
}

exclusive() {
    exec 8>.cache/benchmark.lock
    if ! flock -n 8 || ! flock -n .cache/v3-job.lock true || ! flock -n .cache/v2-night.lock true; then
        echo "Another DealTrace benchmark owns the workspace. No duplicate started." >&2
        exit 75
    fi
}

# Keep recovery inside the original lock and memory scope. The V4 reader
# stops its server on exit and skips atomically completed questions on restart.
v4_generate() {
    local err status attempt last=-1
    local -a saved
    mkdir -p .cache/v4
    shopt -s nullglob
    for attempt in 1 2 3; do
        err=$(mktemp .cache/v4/generation.XXXXXXXX)
        if "$@" 2>"$err"; then
            cat "$err" >&2
            rm -f "$err"
            return 0
        else
            status=$?
        fi
        cat "$err" >&2
        if [[ $status != 1 || $(tail -n 1 "$err") != 'httpx.ReadTimeout: timed out' ]] ||
           ! grep -qE 'dealtrace/v4/run\.py", line [0-9]+, in ask$' "$err"; then
            rm -f "$err"
            return "$status"
        fi
        if [[ -f .cache/llama.log ]]; then
            cp .cache/llama.log "$err.llama.log"
        fi
        saved=(results/v4-test/answers/*.json)
        echo "$(date -Is) V4 reader timed out with ${#saved[@]} answers saved. See $err" >&2
        if (( attempt == 3 || ${#saved[@]} <= last )); then
            return "$status"
        fi
        last=${#saved[@]}
        require_headroom 4096 'local generation retry'
        echo "Resuming V4 from checkpoints (retry $attempt of 2)." >&2
    done
}

mode=$1
shift
case "$mode" in
    run)
        exclusive
        require_headroom 4096 'a benchmark'
        export DEALTRACE_GUARDED=1 DEALTRACE_ROOT="$root" DEALTRACE_NODE_LEASE="$root/.cache/node-lease-$$"
        trap release_node EXIT
        systemd-run --user --scope --collect --quiet -p MemoryHigh=2G -p MemoryMax=3G -p MemorySwapMax=256M -- "$@"
        ;;
    app)
        require_headroom 1536 'the local app'
        exec systemd-run --user --scope --collect --quiet -p MemoryHigh=768M -p MemoryMax=1280M -p MemorySwapMax=128M -- "$@"
        ;;
    database)
        cd "$root"
        if [[ -z ${DEALTRACE_GUARDED:-} ]]; then exclusive; fi
        if [[ "$1" == v2 ]]; then
            require_stopped "$demo" stop
            node=$benchmark
            script=scripts/v2-db.sh
            limits=(--memory=6g --memory-swap=6656m)
            minimum=8192
            stop=v2-stop
            if [[ ${DEALTRACE_V4_NODE:-} == 1 ]]; then
                require_stopped "$benchmark" v2-stop
                node=$temporal
                stop=v4-stop
                mkdir -p .cache/v4/store
            else
                require_stopped "$temporal" v4-stop
            fi
        elif [[ "$1" == demo ]]; then
            require_stopped "$temporal" v4-stop
            require_stopped "$benchmark" v2-stop
            node=$demo
            script=scripts/db.sh
            limits=(--memory=4g --memory-swap=4608m)
            minimum=6144
            stop=stop
        else
            exit 64
        fi
        if running "$node"; then
            if [[ -n ${DEALTRACE_NODE_LEASE:-} && $(cat "$DEALTRACE_NODE_LEASE" 2>/dev/null || true) != "$node" ]]; then
                require_stopped "$node" "$stop"
            fi
        else
            require_headroom "$minimum" "$node"
            if [[ -n ${DEALTRACE_NODE_LEASE:-} ]]; then
                echo "$node" > "$DEALTRACE_NODE_LEASE"
            fi
        fi
        if docker container inspect "$node" >/dev/null 2>&1; then
            docker update "${limits[@]}" "$node" >/dev/null
        fi
        # Apply limits at creation without changing the frozen database scripts.
        (
            docker() {
                if [[ $1 == run ]]; then
                    shift
                    command docker run "${limits[@]}" "$@"
                else
                    command docker "$@"
                fi
            }
            set --
            if [[ "$node" == "$temporal" ]]; then
                # Keep the pinned image, ports and existing auth path. V2/V3 data
                # must not contribute to the label-index scan in V4.
                source <(sed -e 's/^name="dealtrace-v2-/name="dealtrace-v4-/' \
                    -e 's|\.cache/v2/store|.cache/v4/store|g' "$script")
            else
                source "$script"
            fi
        )
        ;;
    release)
        : "${DEALTRACE_NODE_LEASE:?Use the benchmark launcher}"
        release_node
        ;;
    generate)
        if [[ -z ${DEALTRACE_GUARDED:-} ]]; then
            exec bash scripts/resources.sh run bash scripts/resources.sh generate "$@"
        fi
        release_node
        require_stopped "$benchmark" v2-stop
        require_stopped "$demo" stop
        require_stopped "$temporal" v4-stop
        require_headroom 4096 'local generation'
        # The server's cross-request cache is independent of cache_prompt=false.
        export LLAMA_ARG_CACHE_RAM=0
        if [[ $# == 4 && $2 == -um && $3 == dealtrace.timeqa_score && $4 == generate ]]; then
            v4_generate "$@"
        else
            exec "$@"
        fi
        ;;
    stop)
        exclusive
        if [[ ${1:-v2} == v4 ]]; then exec docker stop --timeout 90 "$temporal"; fi
        if [[ ${1:-v2} == demo ]]; then exec docker stop --timeout 90 "$demo"; fi
        exec docker stop --timeout 90 "$benchmark"
        ;;
    *) exit 64 ;;
esac
