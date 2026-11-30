"""Tests for src/notifier.py.

A tiny web server on this computer stands in for the ntfy service, so the
tests send a real web request without touching the internet.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from src import config, notifier

TOPIC = "my-paper-bot-7f3k9x2q8m"


class FakeNtfyServer(BaseHTTPRequestHandler):
    received = []  # every notification that arrived
    reply_with = 200

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        FakeNtfyServer.received.append(
            {"path": self.path, "title": self.headers.get("Title"), "body": self.rfile.read(length).decode("utf-8")}
        )
        self.send_response(FakeNtfyServer.reply_with)
        self.end_headers()

    def log_message(self, *args):
        """Keep the test output quiet."""


@pytest.fixture
def ntfy(monkeypatch, tmp_path):
    """Run the fake ntfy server and point the notifier at it."""
    FakeNtfyServer.received = []
    FakeNtfyServer.reply_with = 200
    server = HTTPServer(("127.0.0.1", 0), FakeNtfyServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("NTFY_SERVER", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path / "logs")
    yield tmp_path / "logs"
    server.shutdown()
    server.server_close()


PENDING = {"symbol": "SPY", "side": "BUY", "quantity": 10, "price": 728.32}


def test_a_notification_is_posted_to_the_topic(ntfy):
    assert notifier.send_notification("Hello", "This is a test.") is True

    assert FakeNtfyServer.received == [{"path": f"/{TOPIC}", "title": "Hello", "body": "This is a test."}]


def test_the_pending_trade_message_says_what_to_do(ntfy):
    assert notifier.notify_pending_trade(PENDING) is True

    [message] = FakeNtfyServer.received
    assert message["title"] == "Paper trade waiting for your decision"
    assert "BUY 10 share(s) of SPY at about $728.32" in message["body"]
    assert "Paper trading only" in message["body"]
    assert "Nothing has been ordered" in message["body"]
    assert "reply APPROVE or REJECT" in message["body"]


def test_the_message_holds_no_keys_or_account_details(ntfy, monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "PKTESTKEY1234567890")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")

    notifier.notify_pending_trade(PENDING)

    body = FakeNtfyServer.received[0]["body"]
    assert "PKTESTKEY1234567890" not in body
    assert "verysecretvalue987654321" not in body


def test_no_topic_means_no_notification(ntfy, monkeypatch, capsys):
    monkeypatch.setenv("NTFY_TOPIC", "")

    assert notifier.send_notification("Hello", "Test") is False
    assert FakeNtfyServer.received == []
    assert "NTFY_TOPIC is not set" in capsys.readouterr().out


@pytest.mark.parametrize("topic", ["has spaces", "bad/slash", "semi;colon", "x" * 65])
def test_a_topic_with_odd_characters_is_refused(ntfy, monkeypatch, topic):
    monkeypatch.setenv("NTFY_TOPIC", topic)

    assert notifier.send_notification("Hello", "Test") is False
    assert FakeNtfyServer.received == []


@pytest.mark.parametrize("server", ["http://ntfy.example.com", "ftp://ntfy.sh", "ntfy.sh"])
def test_an_unprotected_server_address_is_refused(ntfy, monkeypatch, capsys, server):
    monkeypatch.setenv("NTFY_SERVER", server)

    assert notifier.send_notification("Hello", "Test") is False
    assert "must start with https://" in capsys.readouterr().out


def test_a_server_that_cannot_be_reached_does_not_crash(ntfy, monkeypatch, capsys):
    monkeypatch.setenv("NTFY_SERVER", "http://127.0.0.1:9")  # nothing listens here

    assert notifier.send_notification("Hello", "Test") is False

    output = capsys.readouterr().out
    assert "The phone notification could not be sent" in output
    assert TOPIC not in output
    assert TOPIC not in (ntfy / "errors.log").read_text()


def test_a_server_error_is_reported_as_not_sent(ntfy):
    FakeNtfyServer.reply_with = 500

    assert notifier.send_notification("Hello", "Test") is False


def test_the_default_server_is_the_public_ntfy_service():
    assert notifier.DEFAULT_SERVER == "https://ntfy.sh"
