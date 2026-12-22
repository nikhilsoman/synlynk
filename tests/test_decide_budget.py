from unittest.mock import Mock

import pytest

from synlynk import team


def test_budget_abort_before_panel(monkeypatch, capsys):
    runner = Mock()
    monkeypatch.setattr(team, '_pkg', lambda name, *args: {'check_budgets': lambda: False, 'load_config': lambda: {'budget': {'hard_stop': True}}, '_run_agent_sync': runner}.get(name))
    with pytest.raises(SystemExit):
        team.cmd_decide('topic', ['codex'])
    runner.assert_not_called()
    assert 'budget' in capsys.readouterr().out.lower()


def test_default_budget_warning_still_runs_panel(monkeypatch, capsys):
    runner = Mock(return_value='Decision: proceed')

    def check():
        print('budget warning')
        return False

    monkeypatch.setattr(team, '_pkg', lambda name, *args: {'check_budgets': check, 'load_config': lambda: {'budget': {'limit_usd': 10}}, '_run_agent_sync': runner}.get(name))
    team.cmd_decide('topic', ['codex'])
    assert runner.call_count == 2
    assert 'budget warning' in capsys.readouterr().out


def test_panel_call_records_cost(monkeypatch):
    cost, telemetry = Mock(), Mock()
    monkeypatch.setattr(team, '_panel_preflight', lambda *args: {'ok': True})
    monkeypatch.setattr(team.subprocess, 'run', Mock(return_value=Mock(stdout='answer', stderr='', returncode=0)))
    monkeypatch.setattr(team, '_pkg', lambda name, *args: {'update_costs': cost, 'log_telemetry_event': telemetry}.get(name))
    assert team._run_agent_sync('codex', 'question') == 'answer'
    cost.assert_called_once()
    telemetry.assert_called_once()
