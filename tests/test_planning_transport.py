from synlynk.planning.transport import Approval, GitHubTransport, PlanningTransport, Revision


def test_transport_types_are_importable():
    assert Revision and Approval and isinstance(GitHubTransport(repo="o/r", run=lambda args: "{}"), PlanningTransport)
