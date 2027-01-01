import os

import pytest


def resolve(env=None, harness="codex", **fields):
    from synlynk.providers import resolve_gateway_profile

    profile = {"base_url_env": "TEST_ROOT", "model": "test-model", **fields}
    config = {"gateway_profiles": {"test": profile}}
    return resolve_gateway_profile(config, "test", environ=env or {}).resolve_harness_env(harness)


def test_missing_profile():
    from synlynk.providers import resolve_gateway_profile

    assert resolve_gateway_profile({}, "test").resolve_harness_env("codex").status == "unconfigured"


@pytest.mark.parametrize("fields", [{"enabled": False}, {"model": " "}, {"api_key_env": "TEST_KEY"}])
def test_unconfigured_profile(fields):
    assert resolve({"TEST_ROOT": " "}, **fields).status == "unconfigured"


def test_blank_referenced_credential():
    assert resolve({"TEST_ROOT": "https://192.0.2.1/v1", "TEST_KEY": " "},
                   api_key_env="TEST_KEY").status == "unconfigured"


@pytest.mark.parametrize("root", [
    "relative", "https:///v1", "ftp://192.0.2.1", "https://marker@192.0.2.1",
    "https://192.0.2.1?", "https://192.0.2.1#", "https://192.0.2.1:bad",
])
def test_malformed_url_has_safe_validation_failure(root):
    result = resolve({"TEST_ROOT": root})
    assert result.status == "unsupported"
    assert result.validation_failed
    assert root not in result.reason


@pytest.mark.parametrize(("harness", "fields"), [
    ("codex", {"provider_type": "unknown"}),
    ("codex", {"auth_header": "unknown"}),
    ("grok", {"harnesses": ["grok"]}),
    ("claude", {"harnesses": ["claude"]}),
    ("codex", {"harnesses": []}),
])
def test_unsupported_contract(harness, fields):
    result = resolve({"TEST_ROOT": "https://192.0.2.1/v1"}, harness=harness, **fields)
    assert result.status == "unsupported"
    assert not result.env_overrides


def test_intentionally_omitted_credential_clears_inherited_auth():
    result = resolve({"TEST_ROOT": "https://192.0.2.1/v1"})
    assert result.status == "unauthenticated"
    assert result.env_overrides == {"OPENAI_BASE_URL": "https://192.0.2.1/v1"}
    assert {"OPENAI_API_KEY", "CODEX_API_KEY"} <= set(result.clear_env)


def test_authenticated_codex_handoff_is_redacted_and_does_not_mutate_environment(monkeypatch):
    from synlynk.providers import GatewayProvider, resolve_gateway_profile

    root = "https://192.0.2.1/v1"
    marker = "credential-" + "marker"
    monkeypatch.setenv("TEST_ROOT", root)
    monkeypatch.setenv("TEST_KEY", marker)
    before = dict(os.environ)
    provider = resolve_gateway_profile({"gateway_profiles": {"test": {
        "base_url_env": "TEST_ROOT", "api_key_env": "TEST_KEY",
        "model": "test-model", "fallback": "fail",
    }}}, "test")
    assert isinstance(provider, GatewayProvider)
    result = provider.resolve_harness_env("codex")
    assert result.status == "authenticated"
    assert (result.profile_name, result.default_model, result.fallback) == ("test", "test-model", "fail")
    assert result.env_overrides == {"OPENAI_BASE_URL": root, "OPENAI_API_KEY": marker}
    assert "CODEX_API_KEY" in result.clear_env
    assert dict(os.environ) == before
    for diagnostic in (repr(provider), repr(result), result.reason):
        assert marker not in diagnostic
        assert root not in diagnostic


def _provider(env, **fields):
    from synlynk.providers import resolve_gateway_profile

    profile = {"base_url_env": "TEST_ROOT", "model": "test-model", **fields}
    return resolve_gateway_profile(
        {"gateway_profiles": {"test": profile}}, "test", environ=env,
    )


def _scripted_open(script):
    import urllib.error

    calls = []

    def open_request(request, timeout):
        calls.append((request.full_url, request.get_header("Authorization"), timeout))
        action = script.pop(0)
        if isinstance(action, BaseException):
            raise action
        status, body, location = action
        if status != 200:
            from email.message import Message

            headers = Message()
            if location:
                headers["Location"] = location
            raise urllib.error.HTTPError(
                request.full_url, status, "redirect", headers, None,
            )
        payload = body if isinstance(body, bytes) else body.encode()

        class _Body:
            def __init__(self):
                self._offset = 0

            def read(self, size=-1):
                if size is None or size < 0:
                    size = len(payload) - self._offset
                chunk = payload[self._offset:self._offset + size]
                self._offset += len(chunk)
                return chunk

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return _Body()

    return calls, open_request


def test_probe_joins_api_root_and_sends_bearer(monkeypatch):
    calls, open_request = _scripted_open([
        (200, '{"data":[{"id":"route-model"}]}', None),
    ])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    marker = "credential-" + "marker"
    specs = _provider(
        {"TEST_ROOT": "https://192.0.2.1/v1/", "TEST_KEY": marker},
        api_key_env="TEST_KEY",
    ).probe_models(timeout=1.25)
    assert calls[0][0] == "https://192.0.2.1/v1/models"
    assert calls[0][1] == f"Bearer {marker}"
    assert calls[0][2] == pytest.approx(1.25, abs=0.05)
    assert [spec.model_id for spec in specs] == ["route-model"]
    assert marker not in repr(specs)


def test_probe_omits_authorization_without_a_credential(monkeypatch):
    calls, open_request = _scripted_open([
        (200, '{"data":[{"id":"open-model"}]}', None),
    ])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    specs = _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models()
    assert calls[0][0] == "https://192.0.2.1/v1/models"
    assert calls[0][1] is None
    assert calls[0][2] == pytest.approx(5.0, abs=0.05)
    assert [spec.model_id for spec in specs] == ["open-model"]


def test_probe_timeout_returns_no_models(monkeypatch):
    calls, open_request = _scripted_open([TimeoutError("deadline")])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    assert _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models(timeout=0.2) == []
    assert calls[0][2] == pytest.approx(0.2, abs=0.05)


def test_probe_missing_endpoint_does_not_call_transport(monkeypatch):
    calls, open_request = _scripted_open([])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    assert _provider({"TEST_ROOT": ""}).probe_models() == []
    assert calls == []


@pytest.mark.parametrize("body", ["not-json", '{"data":"nope"}', '{"models":{}}'])
def test_probe_malformed_payload_returns_no_models(monkeypatch, body):
    _, open_request = _scripted_open([(200, body, None)])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    assert _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models() == []


def test_probe_drops_invalid_ids_and_keeps_valid_entries(monkeypatch):
    body = (
        '{"data":[{"id":"bad id"},{"id":"file.py:3"},{"name":"ok-model"},'
        '{"id":"also-ok","context_window":4096}]}'
    )
    _, open_request = _scripted_open([(200, body, None)])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    specs = _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models()
    assert [spec.model_id for spec in specs] == ["ok-model", "also-ok"]
    assert specs[1].context_geometry.max_input_tokens == 4096


def test_probe_leaves_missing_prices_unset(monkeypatch):
    body = (
        '{"data":[{"id":"priced","pricing":{"input_per_mtok":1.5}},'
        '{"id":"unpriced","context_window":2048}]}'
    )
    _, open_request = _scripted_open([(200, body, None)])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    priced, unpriced = _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models()
    assert priced.probe_rates["input_per_mtok"] == 1.5
    assert unpriced.probe_rates is None or unpriced.probe_rates.get("input_per_mtok") is None
    assert unpriced.context_geometry.max_input_tokens == 2048


def test_probe_errors_do_not_surface_sensitive_strings(monkeypatch):
    import urllib.error

    marker = "credential-" + "marker"
    root = "https://192.0.2.1/v1"
    _, open_request = _scripted_open([
        urllib.error.URLError(f"failed {marker} at {root}"),
    ])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    provider = _provider({"TEST_ROOT": root, "TEST_KEY": marker}, api_key_env="TEST_KEY")
    assert provider.probe_models() == []
    assert marker not in repr(provider)
    assert root not in repr(provider)


def test_credentials_do_not_follow_a_redirect_to_another_origin(monkeypatch):
    marker = "credential-" + "marker"
    calls, open_request = _scripted_open([
        (302, "", "https://198.51.100.1/v1/models"),
        (200, '{"data":[{"id":"moved-model"}]}', None),
    ])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    specs = _provider(
        {"TEST_ROOT": "https://192.0.2.1/v1", "TEST_KEY": marker},
        api_key_env="TEST_KEY",
    ).probe_models()
    assert [spec.model_id for spec in specs] == ["moved-model"]
    assert calls[0][1] == f"Bearer {marker}"
    assert calls[1][0] == "https://198.51.100.1/v1/models"
    assert calls[1][1] is None
    assert marker not in calls[1][0]


def test_probe_shares_one_deadline_across_redirects_and_body_reads(monkeypatch):
    """Several stages that each fit in the full timeout still share one budget."""
    clock = iter((0.0, 0.0, 0.3, 0.6, 1.05))

    def monotonic():
        return next(clock)

    monkeypatch.setattr("synlynk.providers.time.monotonic", monotonic)
    reads = []
    calls, open_request = _scripted_open([
        (302, "", "/v1/hop-1"),
        (302, "", "/v1/hop-2"),
        (200, '{"data":[{"id":"too-late"}]}', None),
    ])

    def bounded_open(request, timeout):
        body = open_request(request, timeout)
        original = body.read

        def read():
            reads.append(timeout)
            return original()

        body.read = read
        return body

    monkeypatch.setattr("synlynk.providers._open_request", bounded_open)
    specs = _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models(timeout=1.0)
    assert specs == []
    assert reads == []
    assert [round(call[2], 2) for call in calls] == [1.0, 0.7, 0.4]


def test_probe_discards_a_body_that_expires_while_reading(monkeypatch):
    """The shared deadline still applies after a body read has started."""
    clock = {"now": 0.0}

    def monotonic():
        return clock["now"]

    monkeypatch.setattr("synlynk.providers.time.monotonic", monotonic)
    calls, open_request = _scripted_open([
        (200, '{"data":[{"id":"late-model"}]}', None),
    ])

    def slow_open(request, timeout):
        body = open_request(request, timeout)
        original = body.read

        def read(size=-1):
            chunk = original(size)
            clock["now"] = 2.0
            return chunk

        body.read = read
        return body

    monkeypatch.setattr("synlynk.providers._open_request", slow_open)
    specs = _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models(timeout=1.0)
    assert specs == []
    assert len(calls) == 1


@pytest.mark.parametrize("location", [
    "https://192.0.2.1:not-a-port/v1/models",
    "http://[",
])
def test_probe_rejects_malformed_redirect_location(monkeypatch, location):
    marker = "credential-" + "marker"
    calls, open_request = _scripted_open([
        (302, "", location),
        (200, '{"data":[{"id":"should-not-follow"}]}', None),
    ])
    monkeypatch.setattr("synlynk.providers._open_request", open_request)
    provider = _provider(
        {"TEST_ROOT": "https://192.0.2.1/v1", "TEST_KEY": marker},
        api_key_env="TEST_KEY",
    )
    assert provider.probe_models() == []
    assert len(calls) == 1
    rendered = repr(provider)
    assert marker not in rendered
    assert location not in rendered


def _run_socketpair_probe(monkeypatch, server_fn, *, initial_socket_timeout=None, probe_timeout=0.15):
    import http.client
    import socket
    import threading
    import time

    client_sock, server_sock = socket.socketpair()
    stop = threading.Event()
    peer = threading.Thread(target=server_fn, args=(server_sock, stop), daemon=True)
    peer.start()

    def open_real_http_response(request, timeout):
        client_sock.settimeout(
            timeout if initial_socket_timeout is None else initial_socket_timeout
        )
        response = http.client.HTTPResponse(client_sock)
        response.begin()
        return response

    monkeypatch.setattr("synlynk.providers._open_request", open_real_http_response)
    try:
        started = time.monotonic()
        specs = _provider({"TEST_ROOT": "https://192.0.2.1/v1"}).probe_models(timeout=probe_timeout)
        elapsed = time.monotonic() - started
    finally:
        stop.set()
        client_sock.close()
        peer.join(timeout=1.0)
    return specs, elapsed


def test_probe_aborts_slow_streaming_body_promptly(monkeypatch):
    """A real HTTPResponse trickling bytes past the deadline returns promptly."""
    payload = b'{"data":[{"id":"slow-model"}]}'

    def trickle(server_sock, stop):
        try:
            server_sock.sendall(
                f"HTTP/1.1 200 OK\r\nContent-Length: {len(payload)}\r\n\r\n".encode("ascii")
            )
            for idx in range(len(payload)):
                if stop.wait(0.03):
                    break
                server_sock.sendall(payload[idx : idx + 1])
        except OSError:
            pass
        finally:
            server_sock.close()

    specs, elapsed = _run_socketpair_probe(monkeypatch, trickle)
    assert specs == []
    assert elapsed < 0.4


def test_probe_aborts_slow_chunked_body_promptly(monkeypatch):
    """One read1 stays inside chunk framing, so the deadline must not wait on it."""
    # A long chunk-size line, one byte every 30 ms, keeps readline inside
    # HTTPResponse.read1 well past a 150 ms budget (~600 ms before the newline).
    framing = b"1" * 20 + b"\r\nZ\r\n0\r\n\r\n"

    def trickle(server_sock, stop):
        try:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
            )
            for idx in range(len(framing)):
                if stop.wait(0.03):
                    break
                server_sock.sendall(framing[idx:idx + 1])
        except OSError:
            pass
        finally:
            server_sock.close()

    specs, elapsed = _run_socketpair_probe(monkeypatch, trickle)
    assert specs == []
    assert elapsed < 0.4


def test_probe_updates_http_response_socket_timeout_to_remaining_budget(monkeypatch):
    """_read_bounded tightens the underlying HTTPResponse socket timeout."""

    def stall_after_headers(server_sock, stop):
        try:
            server_sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 30\r\n\r\n")
            stop.wait(2.0)
        except OSError:
            pass
        finally:
            server_sock.close()

    specs, elapsed = _run_socketpair_probe(
        monkeypatch, stall_after_headers, initial_socket_timeout=2.0,
    )
    assert specs == []
    assert elapsed < 0.4
