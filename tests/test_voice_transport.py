"""Run: python -m tests.test_voice_transport"""
from types import SimpleNamespace

from radio.audio import describe_voice_transport


def client(version: int, session: object) -> SimpleNamespace:
    return SimpleNamespace(
        _connection=SimpleNamespace(dave_protocol_version=version, dave_session=session, mode="m", endpoint="e")
    )


def test_brief_never_hides_a_problem() -> None:
    assert describe_voice_transport(client(1, object()), brief=True) == "voice connection OK"
    assert "endpoint=e" in describe_voice_transport(client(1, object()))
    for broken in (client(0, None), client(0, object()), client(1, None)):
        assert "dave_protocol=" in describe_voice_transport(broken, brief=True)
    assert describe_voice_transport(None, brief=True) == "transport=unknown"


if __name__ == "__main__":
    test_brief_never_hides_a_problem()
    print("ok")
