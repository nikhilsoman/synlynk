from synlynk.planning.ingest import parse_role_directive

def test_parses_authorized_directive():
    d = parse_role_directive('@qa please review', author='owner', owner='owner')
    assert (d.role, d.instruction, d.authorized) == ('qa', 'please review', True)

def test_ignores_unknown_and_fenced_directives():
    assert parse_role_directive('@nobody hi', author='a', owner='a') is None
    assert parse_role_directive('```\n@qa hi\n```', author='a', owner='a') is None
