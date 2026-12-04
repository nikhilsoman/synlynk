import multiprocessing

import pytest

from synlynk.graph_generation import writer_lock


def _hold_writer_lock(repo, ready):
    with writer_lock(repo, timeout=5):
        ready.send("held")
        multiprocessing.Event().wait()


def _try_writer_lock(repo, timeout, result):
    try:
        with writer_lock(repo, timeout=timeout):
            result.send("acquired")
    except TimeoutError:
        result.send("timed-out")


def _assert_process_lock_result(ctx, repo, expected, timeout=0.3):
    result_parent, result_child = ctx.Pipe(duplex=False)
    contender = ctx.Process(target=_try_writer_lock, args=(repo, timeout, result_child))
    contender.start()
    assert result_parent.poll(5)
    assert result_parent.recv() == expected
    contender.join(5)
    assert contender.exitcode == 0


def test_writer_lock_is_released_when_holder_raises(tmp_path):
    ctx = multiprocessing.get_context("fork")
    with pytest.raises(RuntimeError, match="build failed"):
        with writer_lock(str(tmp_path), timeout=1):
            _assert_process_lock_result(ctx, str(tmp_path), "timed-out")
            raise RuntimeError("build failed")

    _assert_process_lock_result(ctx, str(tmp_path), "acquired", timeout=1)


def test_writer_lock_is_released_when_holder_is_killed(tmp_path):
    ctx = multiprocessing.get_context("fork")
    ready_parent, ready_child = ctx.Pipe(duplex=False)
    holder = ctx.Process(target=_hold_writer_lock, args=(str(tmp_path), ready_child))
    holder.start()
    try:
        assert ready_parent.poll(5)
        assert ready_parent.recv() == "held"

        with pytest.raises(TimeoutError):
            with writer_lock(str(tmp_path), timeout=0.3):
                pass
    finally:
        holder.terminate()
        holder.join(5)
    assert not holder.is_alive()

    with writer_lock(str(tmp_path), timeout=1):
        pass
