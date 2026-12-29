import threading

from synlynk.daemon_stall_dump import maybe_dump_stall


def test_stall_episodes(tmp_path):
    heartbeat = tmp_path / 'heartbeat'
    state = {}
    heartbeat.write_text('1000')
    assert maybe_dump_stall(heartbeat, tmp_path, 1100, state=state) is None
    dump = maybe_dump_stall(heartbeat, tmp_path, 1121, state=state)
    assert dump.is_file()
    assert threading.current_thread().name in dump.read_text()
    assert 'test_stall_episodes' in dump.read_text()
    assert maybe_dump_stall(heartbeat, tmp_path, 1150, state=state) is None
    heartbeat.write_text('1100')
    assert maybe_dump_stall(heartbeat, tmp_path, 1221, state=state).is_file()
