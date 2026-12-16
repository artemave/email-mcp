import pytest

from email_gateway.jmap import (
    CORE,
    MAIL,
    ForbiddenMethodError,
    JmapClient,
    JmapMethodError,
    Session,
    WritableAccountError,
    unpack_response,
)


def session_json(is_read_only):
    return {
        "apiUrl": "https://api.example.com/jmap/api/",
        "primaryAccounts": {MAIL: "u1"},
        "accounts": {"u1": {"isReadOnly": is_read_only}},
        "capabilities": {CORE: {"maxObjectsInGet": 500}},
    }


def test_session_from_read_only_account():
    session = Session.from_json(session_json(is_read_only=True))
    assert session == Session(
        api_url="https://api.example.com/jmap/api/", account_id="u1", max_objects_in_get=500
    )


def test_session_rejects_writable_account():
    with pytest.raises(WritableAccountError):
        Session.from_json(session_json(is_read_only=False))


@pytest.mark.parametrize(
    "method", ["Email/set", "Email/import", "Mailbox/set", "Email/copy", "EmailSubmission/set"]
)
def test_client_refuses_non_read_methods_before_any_request(method):
    client = JmapClient(Session("http://127.0.0.1:9/", "u1", 1), "token")
    with pytest.raises(ForbiddenMethodError):
        client.call(method, {})


def test_unpack_response_returns_method_args():
    response = {"methodResponses": [["Email/get", {"list": [], "state": "s1"}, "0"]]}
    assert unpack_response("Email/get", response) == {"list": [], "state": "s1"}


def test_unpack_response_raises_method_errors():
    response = {"methodResponses": [["error", {"type": "unknownMethod"}, "0"]]}
    with pytest.raises(JmapMethodError, match="Email/get: unknownMethod") as error:
        unpack_response("Email/get", response)
    assert error.value.type == "unknownMethod"
