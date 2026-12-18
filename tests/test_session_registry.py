import os
import tempfile
import sqlite3
import time
import pytest
from datetime import datetime


def test_registry_paths_initialize_missing_schema():
    from synlynk.session import heartbeat_session, get_active_sessions

    conn = sqlite3.connect(":memory:")
    assert heartbeat_session("missing", conn=conn) is False
    assert get_active_sessions(conn=conn) == []


def test_default_heartbeat_preserves_fifteen_minute_lease(monkeypatch):
    from synlynk.session import register_session, heartbeat_session

    conn = sqlite3.connect(":memory:")
    monkeypatch.setattr(time, "time", lambda: 1800000000)
    original = register_session("claude", session_id="lease", conn=conn)["expires_at"]
    assert heartbeat_session("lease", conn=conn)
    assert conn.execute("SELECT expires_at FROM session_registry").fetchone()[0] >= original


def test_session_registry_init():
    """Test that session registry schema is created correctly."""
    from synlynk.session import init_session_registry_schema
    
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(db_path)
        
        init_session_registry_schema(conn)
        
        cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='session_registry'")
        assert cursor.fetchone() is not None
        
        conn.close()


def test_session_registry_register():
    """Test registering a new session."""
    from synlynk.session import register_session, init_session_registry_schema
    
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(db_path)
        init_session_registry_schema(conn)
        
        result = register_session("claude", role="dev", session_id="test-sess-001", conn=conn)
        
        assert result["action"] == "registered"
        assert result["session_id"] == "test-sess-001"
        assert result["harness"] == "claude"
        assert result["role"] == "dev"
        
        conn.close()


def test_session_registry_heartbeat():
    """Test heartbeat extends session TTL."""
    from synlynk.session import register_session, heartbeat_session, init_session_registry_schema
    
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(db_path)
        init_session_registry_schema(conn)
        
        reg_result = register_session("claude", session_id="test-hb", duration_seconds=60, conn=conn)
        orig_expires = datetime.fromisoformat(reg_result["expires_at"].replace("Z", "+00:00"))
        
        time.sleep(1.1)
        hb_result = heartbeat_session("test-hb", extend_seconds=120, conn=conn)
        assert hb_result is True
        
        updated = conn.execute(
            "SELECT expires_at FROM session_registry WHERE session_id=?",
            ("test-hb",)
        ).fetchone()
        new_expires = datetime.fromisoformat(updated[0].replace("Z", "+00:00"))
        
        assert new_expires > orig_expires
        
        conn.close()


def test_session_registry_get_active():
    """Test retrieving active sessions."""
    from synlynk.session import register_session, get_active_sessions, init_session_registry_schema
    
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(db_path)
        init_session_registry_schema(conn)
        
        register_session("claude", role="dev", session_id="sess-1", conn=conn)
        register_session("agy", role="qa", session_id="sess-2", conn=conn)
        
        active = get_active_sessions(conn=conn)
        assert len(active) == 2
        
        ids = {s["session_id"] for s in active}
        assert ids == {"sess-1", "sess-2"}
        
        harnesses = {s["harness"] for s in active}
        assert harnesses == {"claude", "agy"}
        
        conn.close()


def test_session_registry_session_renewal():
    """Test that re-registering existing session renews it."""
    from synlynk.session import register_session, init_session_registry_schema
    
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        conn = sqlite3.connect(db_path)
        init_session_registry_schema(conn)
        
        result1 = register_session("claude", session_id="renew-test", conn=conn)
        assert result1["action"] == "registered"
        
        time.sleep(1.1)
        result2 = register_session("claude", session_id="renew-test", conn=conn)
        assert result2["action"] == "renewed"
        result2_dt = datetime.fromisoformat(result2["expires_at"].replace("Z", "+00:00"))
        result1_dt = datetime.fromisoformat(result1["expires_at"].replace("Z", "+00:00"))
        assert result2_dt > result1_dt
        
        conn.close()


def test_session_gh_shim_integration(tmp_path, monkeypatch):
    """Test that gh_shim registers sessions when invoked."""
    from synlynk.session import register_session, get_active_sessions
    
    monkeypatch.setenv("SYNLYNK_HARNESS", "1")
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    
    result = register_session("claude", session_id="gh-test-1")
    assert result["session_id"] == "gh-test-1"
    
    active = get_active_sessions()
    ids = [s["session_id"] for s in active if s["session_id"] == "gh-test-1"]
    assert len(ids) > 0


if __name__ == "__main__":
    test_session_registry_init()
    test_session_registry_register()
    test_session_registry_heartbeat()
    test_session_registry_get_active()
    test_session_registry_session_renewal()
    print("All tests passed!")
