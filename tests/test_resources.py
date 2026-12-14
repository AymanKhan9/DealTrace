"""Exercise the launchers with fake Docker and systemd, without an actual workload."""

import os
import shutil
import subprocess

import pytest


@pytest.fixture()
def sandbox(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy("scripts/resources.sh", scripts)
    shutil.copy("Makefile", tmp_path)
    (scripts / "v2-db.sh").write_text("touch .cache/running\n")
    (scripts / "db.sh").write_text("touch .cache/demo\n")
    (scripts / "v3-job.sh").write_text('echo "job $1" >> .cache/events\n')
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, text in {
        "systemd-run": 'echo "$*" >> .cache/events\nwhile [[ $1 != -- ]]; do shift; done\nshift\nexec "$@"',
        "awk": "echo 12000",
        "uv": ":",
        "docker": """echo "docker $*" >> .cache/events
file=.cache/demo
if [[ ${!#} == dealtrace-v2-* ]]; then file=.cache/running; fi
if [[ ${!#} == dealtrace-v4-* ]]; then file=.cache/temporal; fi
case "$1" in
    inspect) if test -e "$file"; then echo true; else echo false; fi ;;
    stop) rm -f "$file" ;;
esac""",
    }.items():
        script = tools / name
        script.write_text("#!/bin/bash\n" + text + "\n")
        script.chmod(0o700)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("DEALTRACE_", "MAKE", "MFLAGS"))
    }
    env["PATH"] = str(tools) + ":" + env["PATH"]

    def run(*args):
        return subprocess.run(
            args, cwd=tmp_path, env=env, capture_output=True, text=True, check=False
        )

    return run


def test_guarded_make_forwards_version_and_cleans_up(tmp_path, sandbox):
    result = sandbox("make", "VERSION=v3", "eval")
    assert result.returncode == 0, result.stderr
    events = (tmp_path / ".cache/events").read_text()
    assert "MemoryMax=3G" in events and "MemorySwapMax=256M" in events
    assert "docker update --memory=6g" in events
    assert (
        events.index("job dev") < events.index("job test") < events.index("docker stop")
    )
    assert not (tmp_path / ".cache/running").exists()


def test_conflicting_jobs_fail_before_launch(tmp_path, sandbox):
    import fcntl

    (tmp_path / ".cache").mkdir()
    for name in ("benchmark", "v3-job", "v2-night"):
        with (tmp_path / ".cache" / (name + ".lock")).open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert (
                sandbox("bash", "scripts/resources.sh", "run", "true").returncode == 75
            )
    assert not (tmp_path / ".cache/events").exists()


def test_failure_and_pre_generation_cleanup(tmp_path, sandbox):
    for command, status in [
        ("exit 12", 12),
        ("bash scripts/resources.sh generate test ! -e .cache/running", 0),
    ]:
        result = sandbox(
            "bash",
            "scripts/resources.sh",
            "run",
            "bash",
            "-ec",
            "bash scripts/resources.sh database v2; " + command,
        )
        assert result.returncode == status, result.stderr
        assert not (tmp_path / ".cache/running").exists()


def test_headroom_gate(tmp_path, sandbox):
    (tmp_path / "bin/awk").write_text("#!/bin/bash\necho 1000\n")
    r = sandbox("bash", "scripts/resources.sh", "run", "true")
    assert r.returncode == 75 and "MiB" in r.stderr
    assert not (tmp_path / ".cache/events").exists()


@pytest.mark.parametrize(("manual", "other"), [("db", "v2-db"), ("v2-db", "db")])
def test_manual_database_blocks_other_node_and_qwen(tmp_path, sandbox, manual, other):
    assert sandbox("make", manual).returncode == 0
    assert sandbox("make", other).returncode != 0
    result = sandbox("bash", "scripts/resources.sh", "generate", "true")
    assert result.returncode == 75
    assert "docker stop" not in (tmp_path / ".cache/events").read_text()


def test_demo_released_before_generation(tmp_path, sandbox):
    result = sandbox(
        "bash",
        "scripts/resources.sh",
        "run",
        "bash",
        "-ec",
        "make db; bash scripts/resources.sh generate test ! -e .cache/demo",
    )
    assert result.returncode == 0, result.stderr


def test_database_headroom(tmp_path, sandbox):
    (tmp_path / "bin/awk").write_text("#!/bin/bash\necho 5000\n")
    for role in ("demo", "v2"):
        assert (
            sandbox("bash", "scripts/resources.sh", "database", role).returncode == 75
        )


def test_v4_uses_distinct_store_and_stops_only_its_own_node(tmp_path, sandbox):
    script = tmp_path / "scripts/v2-db.sh"
    script.write_text(
        'name="dealtrace-v2-$(pwd | sha256sum | cut -c1-10)"\n'
        'echo "$name .cache/v2/store .cache/v2/token" >> .cache/events\n'
        "touch .cache/temporal\n"
    )
    result = sandbox(
        "bash",
        "scripts/resources.sh",
        "run",
        "env",
        "DEALTRACE_V4_NODE=1",
        "bash",
        "scripts/resources.sh",
        "database",
        "v2",
    )
    assert result.returncode == 0, result.stderr
    events = (tmp_path / ".cache/events").read_text()
    assert ".cache/v4/store .cache/v2/token" in events
    assert "docker stop --timeout 90 dealtrace-v4-" in events
    assert "docker stop --timeout 90 dealtrace-v2-" not in events


def test_qwen_cache_disabled_only_for_generation(sandbox):
    result = sandbox(
        "env",
        "LLAMA_ARG_CACHE_RAM=8192",
        "bash",
        "scripts/resources.sh",
        "run",
        "bash",
        "-ec",
        """test "$LLAMA_ARG_CACHE_RAM" = 8192
        bash scripts/resources.sh generate bash -ec 'test "$LLAMA_ARG_CACHE_RAM" = 0'
        test "$LLAMA_ARG_CACHE_RAM" = 8192""",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("failure", "expected_calls", "result_code"),
    [
        ("temporary", 2, 0),
        ("persistent", 3, 1),
        ("stuck", 2, 1),
        ("other_timeout", 1, 1),
        ("freeze", 1, 1),
        ("killed", 1, 137),
    ],
)
def test_qwen_recovery(tmp_path, sandbox, failure, expected_calls, result_code):
    fake = tmp_path / "bin" / "reader"
    fake.write_text(
        """#!/bin/bash
set -eu
test "$LLAMA_ARG_CACHE_RAM" = 0
if flock -n .cache/benchmark.lock true; then exit 81; fi
echo attempt >> .cache/calls
n=$(wc -l < .cache/calls)
mkdir -p results/v4-test/answers
echo "server $n" > .cache/llama.log
if [[ $n -gt 1 ]]; then
    test -f results/v4-test/answers/1.json
    test "$(cat results/v4-test/answers/1.json)" = "saved 1"
fi
if [[ "$FAILURE" != stuck || $n == 1 ]]; then
    echo "saved $n" > "results/v4-test/answers/$n.json"
fi
case "$FAILURE" in
    temporary) if [[ "$n" == 2 ]]; then exit 0; fi ;;
    killed) exit 137 ;;
    freeze) echo 'ValueError: Changed source' >&2; exit 1 ;;
    other_timeout) echo 'httpx.ReadTimeout: timed out' >&2; exit 1 ;;
esac
echo '  File "/archive/dealtrace/v4/run.py", line 217, in ask' >&2
echo 'httpx.ReadTimeout: timed out' >&2
exit 1
"""
    )
    fake.chmod(0o700)
    result = sandbox(
        "env",
        f"FAILURE={failure}",
        "bash",
        "scripts/resources.sh",
        "generate",
        str(fake),
        "-um",
        "dealtrace.timeqa_score",
        "generate",
    )
    assert result.returncode == result_code, result.stderr
    cache = tmp_path / ".cache"
    assert len((cache / "calls").read_text().splitlines()) == expected_calls
    assert (cache / "events").read_text().count("MemoryHigh=2G") == 1
    if expected_calls > 1:
        assert "server 1\n" in [
            path.read_text() for path in (cache / "v4").glob("*.llama.log")
        ]
