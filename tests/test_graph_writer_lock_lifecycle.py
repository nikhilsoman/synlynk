import multiprocessing

import pytest

from synlynk.graph_generation import writer_lock


def _hold_writer_lock(repo, ready):
    with writer_lock(repo, timeout=5):
        ready.send("held")
        multiprocessing.Event().wait()


def test_writer_lock_is_released_when_holder_raises(tmp_path):
    with pytest.raises(RuntimeError, match="build failed"):
        with writer_lock(str(tmp_path), timeout=1):
            raise RuntimeError("build failed")

    with writer_lock(str(tmp_path), timeout=1):
        pass


def test_writer_lock_is_released_when_holder_is_killed(tmp_path):
    ctx = multiprocessing.get_context("fork")
    ready_parent, ready_child = ctx.Pipe(duplex=False)
    holder = ctx.Process(target=_hold_writer_lock, args=(str(tmp_path), ready_child))
    holder.start()
    assert ready_parent.poll(5)
    assert ready_parent.recv() == "held"

    holder.terminate()
    holder.join(5)
    assert not holder.is_alive()

    with writer_lock(str(tmp_path), timeout=1):
        pass
