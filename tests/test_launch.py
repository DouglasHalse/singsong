from singsong.launch import _parse_health, ensure_and_open, target_path, wait_for_health


def test_parse_health_only_accepts_singsong():
    assert _parse_health(200, {"app": "singsong", "setup_complete": False}) == {
        "app": "singsong",
        "setup_complete": False,
    }
    assert _parse_health(500, {"app": "singsong"}) is None
    assert _parse_health(200, {"app": "other"}) is None
    assert _parse_health(200, []) is None


def test_target_path_is_always_the_host_screen():
    assert target_path({"app": "singsong", "setup_complete": True}) == "/host"
    assert target_path({"app": "singsong", "setup_complete": False}) == "/host"
    assert target_path(None) == "/host"


def test_wait_for_health_polls_until_ready():
    ref = {"t": 0.0}
    calls = []

    def clock():
        return ref["t"]

    def sleep(seconds):
        ref["t"] += seconds

    def fetch(url):
        calls.append(url)
        return {"app": "singsong"} if len(calls) >= 3 else None

    health = wait_for_health(
        "http://x", timeout_sec=5, fetch=fetch, clock=clock, sleep=sleep, step=1
    )
    assert health == {"app": "singsong"}
    assert len(calls) == 3


def test_ensure_and_open_reuses_running_server(tmp_path):
    opened = []
    spawns = []

    def fetch(url):
        return {"app": "singsong", "setup_complete": True}

    def spawn(*args, **kwargs):
        spawns.append((args, kwargs))

    def should_not_wait(url):
        raise AssertionError("wait must not run when the server is already up")

    result = ensure_and_open(
        "http://localhost:8765",
        repo_root=tmp_path,
        python_executable="py",
        fetch=fetch,
        wait=should_not_wait,
        spawn=spawn,
        opener=opened.append,
    )
    assert result == "already-running"
    assert opened == ["http://localhost:8765/host"]
    assert spawns == []


def test_ensure_and_open_starts_server_and_opens_host_with_incomplete_setup(tmp_path):
    opened = []
    spawns = []
    log = tmp_path / "logs" / "host.log"

    def fetch(url):
        return None

    def wait(url):
        return {"app": "singsong", "setup_complete": False}

    def spawn(args, **kwargs):
        spawns.append((args, kwargs))

    result = ensure_and_open(
        "http://localhost:8765",
        repo_root=tmp_path,
        python_executable="pythonw",
        log_path=log,
        fetch=fetch,
        wait=wait,
        spawn=spawn,
        opener=opened.append,
    )
    assert result == "started"
    assert opened == ["http://localhost:8765/host"]
    assert spawns and spawns[0][0] == ["pythonw", "-m", "singsong"]
    assert spawns[0][1]["cwd"] == str(tmp_path)
    assert log.exists()
