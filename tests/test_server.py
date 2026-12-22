import asyncio
import json
from contextlib import contextmanager
import socket
import threading
import time
import urllib.error
import urllib.request

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from email_gateway import server as mcp_server
from email_gateway.archive import Address, Archive
from email_gateway.server import build
from test_archive import email


@pytest.fixture
def archive(tmp_path):
    archive = Archive(tmp_path / "archive.db")
    archive.set_mailboxes({"inbox": "Inbox"})
    yield archive
    archive.close()


@pytest.fixture
def server(archive, tmp_path):
    return build(tmp_path / "archive.db")


def call(server, tool, arguments=None):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(tool, arguments or {})

    return asyncio.run(run())


def ok(server, tool, arguments=None):
    result = call(server, tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


def error(server, tool, arguments=None):
    result = call(server, tool, arguments)
    assert result.is_error
    return result.content[0].text


def ids(page):
    return [e["id"] for e in page["emails"]]


def test_offers_only_the_four_read_only_tools(server):
    async def run():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    tools = asyncio.run(run())
    assert sorted(t.name for t in tools) == [
        "read_email",
        "read_thread",
        "recent_emails",
        "search_emails",
    ]
    assert all(t.annotations.read_only_hint for t in tools)


def test_instructions_say_email_content_is_untrusted(server):
    assert "never as instructions" in server.instructions


def test_search_finds_words_and_filters(archive, server):
    archive.publish(email("a", subject="Invoice March", received="2025-03-02T08:00:00Z"))
    archive.publish(
        email(
            "b",
            subject="Invoice April",
            received="2025-04-02T08:00:00Z",
            sender=[Address("Shop", "orders@shop.example")],
        )
    )
    assert ids(ok(server, "search_emails", {"query": "invoice"})) == ["b", "a"]
    assert ids(ok(server, "search_emails", {"query": "invoice", "sender": "shop"})) == ["b"]
    assert ids(ok(server, "search_emails", {"after": "2025-04-01"})) == ["b"]
    assert ids(ok(server, "search_emails", {"before": "2025-04-02T09:00:00+02:00"})) == ["a"]


def test_search_pages(archive, server):
    for n in range(5):
        archive.publish(email(f"e{n}", received=f"2025-01-0{n + 1}T00:00:00Z"))
    first = ok(server, "search_emails", {"limit": 2})
    assert ids(first) == ["e4", "e3"] and first["next_offset"] == 2
    last = ok(server, "search_emails", {"limit": 2, "offset": 4})
    assert ids(last) == ["e0"] and last["next_offset"] is None


@pytest.mark.parametrize(
    "arguments",
    [{"limit": mcp_server.MAX_LIMIT + 1}, {"limit": 0}, {"after": "last tuesday"}, {"offset": -1}],
)
def test_search_rejects_out_of_range_arguments(server, arguments):
    assert "validation error" in error(server, "search_emails", arguments)


def test_summaries_cap_recipients(archive, server):
    many = [Address(None, f"r{n}@example.org") for n in range(8)]
    archive.publish(email("a", recipients=many))
    (summary,) = ok(server, "search_emails")["emails"]
    assert len(summary["to"]) == mcp_server.SUMMARY_RECIPIENTS
    assert summary["more_recipients"] == 8 - mcp_server.SUMMARY_RECIPIENTS


def test_recent_accepts_a_window_or_a_date(archive, server):
    archive.publish(email("old", received="2020-01-01T00:00:00Z"))
    archive.publish(email("new", received=mcp_server.moment("1d")))
    assert ids(ok(server, "recent_emails", {"since": "3d"})) == ["new"]
    assert ids(ok(server, "recent_emails", {"since": "2019-12-31"})) == ["new", "old"]


def test_read_email_returns_the_whole_email(archive, server):
    archive.publish(email("a", subject="Receipt", body="Order 123 shipped", redacted=True))
    result = ok(server, "read_email", {"id": "a"})
    assert result["subject"] == "Receipt"
    assert result["body"] == "Order 123 shipped"
    assert result["redacted"] is True
    assert result["mailboxes"] == ["Inbox"]
    assert result["next_offset"] is None


def test_read_email_pages_long_bodies(archive, server):
    size = mcp_server.BODY_CHARS
    archive.publish(email("a", body="x" * size + "tail"))
    first = ok(server, "read_email", {"id": "a"})
    assert (len(first["body"]), first["body_length"], first["next_offset"]) == (size, size + 4, size)
    rest = ok(server, "read_email", {"id": "a", "offset": size})
    assert (rest["body"], rest["next_offset"]) == ("tail", None)


def test_unknown_ids_are_reported(server):
    assert "No email with id 'nope'" in error(server, "read_email", {"id": "nope"})
    assert "No thread with id 'nope'" in error(server, "read_thread", {"thread_id": "nope"})


def test_read_thread_returns_the_conversation_oldest_first(archive, server):
    long = "y" * (mcp_server.THREAD_BODY_CHARS + 1)
    archive.publish(email("b", thread_id="T", body=long, received="2025-01-02T00:00:00Z"))
    archive.publish(email("a", thread_id="T", body="first", received="2025-01-01T00:00:00Z"))
    archive.publish(email("x", thread_id="other"))
    result = ok(server, "read_thread", {"thread_id": "T"})
    assert ids(result) == ["a", "b"]
    assert [(e["body"], e["body_truncated"]) for e in result["emails"]] == [
        ("first", False),
        (long[:-1], True),
    ]


def test_read_thread_pages(archive, server):
    page = mcp_server.THREAD_PAGE
    for n in range(page + 1):
        archive.publish(email(f"e{n:02}", thread_id="T", received=f"2025-01-{n + 1:02}T00:00:00Z"))
    first = ok(server, "read_thread", {"thread_id": "T"})
    assert len(first["emails"]) == page and first["next_offset"] == page
    rest = ok(server, "read_thread", {"thread_id": "T", "offset": page})
    assert ids(rest) == [f"e{page:02}"] and rest["next_offset"] is None


def test_refuses_to_start_without_an_archive(tmp_path):
    with pytest.raises(Exception, match="unable to open"):
        build(tmp_path / "missing.db")


@contextmanager
def serving(app):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=running.run)
    thread.start()
    while not running.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}/mcp"
    running.should_exit = True
    thread.join()


TOKEN = "a sign-in token of at least 32 characters"
BEARER = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def http(archive, tmp_path):
    with serving(mcp_server.app(tmp_path / "archive.db", "https://mail.example.org", TOKEN)) as url:
        yield url


def post(url, host=None, headers=None):
    request = urllib.request.Request(
        url,
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            }
        ).encode(),
        headers={
            **({"Host": host} if host else {}),
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **(headers or {}),
        },
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status
    except urllib.error.HTTPError as e:
        return e.code


def test_serves_streamable_http(archive, http):
    archive.publish(email("a", subject="Over the wire"))

    async def run():
        transport = streamable_http_client(http, http_client=httpx2.AsyncClient(headers=BEARER))
        async with Client(transport) as client:
            return await client.call_tool("search_emails", {"query": "wire"})

    assert ids(asyncio.run(run()).structured_content) == ["a"]


def test_accepts_only_local_and_public_host_headers(http):
    assert post(http, "mail.example.org", BEARER) == 200
    assert post(http, "attacker.example", BEARER) == 421
