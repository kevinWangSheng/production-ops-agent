"""#899: a deadline cancel from another thread shuts the socket down and
leaves the close to the thread that owns it.

Closing the fd from the cancelling thread can lose the blocked reader's
wakeup on macOS (measured on bare sockets; the redis watchdog fix is the same
change). The lost wakeup is a few-in-200 race, so these tests assert the
deterministic property instead: after a cancel the reader ends promptly and
the cancelling thread has not closed the socket.
"""

from __future__ import annotations

import socket
import threading
import time
from datetime import datetime, timezone
from http.client import HTTPSConnection

import pytest

from opspilot.investigation import client as model_client
from opspilot.observer import prometheus
from opspilot.observer.prometheus import PrometheusReadOnlySource
from opspilot.tools.http_deadline import RequestSockets

PROMPT = 2.0  # seconds a woken reader may take; its own timeout is 20 s


@pytest.fixture
def stalled():
    """A listener that accepts and then says nothing."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    accepted: list[socket.socket] = []

    def accept() -> None:
        while True:
            try:
                accepted.append(server.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept, daemon=True).start()
    try:
        yield server.getsockname()
    finally:
        server.close()
        for conn in accepted:
            conn.close()


class _Reader:
    """A thread blocked in ``recv`` on ``sock``, as a request's thread is."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self._started = threading.Event()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        assert self._started.wait(5)
        time.sleep(0.05)  # let it reach recv

    def _read(self) -> None:
        self._started.set()
        try:
            self.sock.recv(1)
        except OSError:
            pass

    def woke(self) -> bool:
        self.thread.join(PROMPT)
        return not self.thread.is_alive()


def test_http_deadline_abort_wakes_the_reader_and_leaves_the_close_to_it(stalled):
    sockets = RequestSockets(20)
    sock = sockets.connect(stalled)
    try:
        reader = _Reader(sock)
        sockets.abort()
        assert sock.fileno() != -1, "abort closed a socket another thread is reading"
        assert reader.woke(), "the blocked reader did not end after abort"
    finally:
        sock.close()


def test_http_deadline_refuses_a_socket_registered_after_abort(stalled):
    sockets = RequestSockets(20)
    sockets.abort()
    late = socket.create_connection(stalled)
    with pytest.raises(TimeoutError):
        sockets.keep(late)
    assert late.fileno() == -1, "its own thread must close a refused socket"


def test_http_deadline_drops_a_connection_that_completes_after_abort(
    stalled, monkeypatch
):
    """shutdown() cannot stop a connect in progress; the socket that then
    connects must not be handed on to carry a request."""
    sockets = RequestSockets(20)
    made: list[socket.socket] = []
    connect = socket.socket.connect

    def connect_then_deadline(self, address):
        made.append(self)
        connect(self, address)
        sockets.abort()  # the deadline passes while connect() is blocked

    monkeypatch.setattr(socket.socket, "connect", connect_then_deadline)
    with pytest.raises(TimeoutError):
        sockets.connect(stalled)
    assert made and all(sock.fileno() == -1 for sock in made)


def test_model_client_abort_wakes_the_reader_and_leaves_the_close_to_it(stalled):
    handler = model_client._RecordingHTTPSHandler()
    connection = HTTPSConnection("127.0.0.1")
    sock = socket.create_connection(stalled, timeout=20)
    connection.sock = sock
    handler.current = connection
    try:
        reader = _Reader(sock)
        handler.abort()
        assert sock.fileno() != -1, "abort closed a socket another thread is reading"
        assert reader.woke(), "the blocked reader did not end after abort"
        assert handler.current is None
        handler.abort()  # nothing in flight: a no-op
    finally:
        sock.close()


def test_observer_cut_leaves_the_close_to_the_worker(stalled, monkeypatch):
    """The Observer's caller cuts a stalled query at its deadline; the worker
    thread closes the socket and gives its slot back."""
    closed_on: list[str] = []
    request_sockets: list[socket.socket] = []
    cancelled_on: list[str] = []
    close = socket.socket.close
    arm, cancel = prometheus._arm, prometheus._cancel

    def arm_past_the_deadline(conn, deadline):
        # The worker's own socket timeout equals the time left, so it usually
        # ends by itself just before the caller's wait does. Keep it blocked,
        # so the caller's cut is what ends it, every time.
        arm(conn, deadline)
        if conn.sock is not None:
            if conn.sock not in request_sockets:
                request_sockets.append(conn.sock)
            conn.sock.settimeout(20)

    def recording_cancel(sock):
        cancelled_on.append(threading.current_thread().name)
        cancel(sock)

    def recording(self):
        # only the request's own socket: another test's leftover socket may
        # be collected, and so closed, on this thread meanwhile
        if any(self is sock for sock in request_sockets):
            closed_on.append(threading.current_thread().name)
        close(self)

    monkeypatch.setattr(socket.socket, "close", recording)
    monkeypatch.setattr(prometheus, "_arm", arm_past_the_deadline)
    monkeypatch.setattr(prometheus, "_cancel", recording_cancel)
    before = prometheus._IN_FLIGHT.count
    source = PrometheusReadOnlySource(f"http://127.0.0.1:{stalled[1]}")
    started = time.monotonic()
    result = source.instant(
        "up", at=datetime(2026, 12, 1, tzinfo=timezone.utc), timeout_seconds=1
    )
    elapsed = time.monotonic() - started
    assert result.status != "ok", result
    assert elapsed < 1 + PROMPT, elapsed
    end = time.monotonic() + PROMPT
    while prometheus._IN_FLIGHT.count > before and time.monotonic() < end:
        time.sleep(0.02)
    assert prometheus._IN_FLIGHT.count <= before, "the cut worker did not end"
    assert threading.current_thread().name in cancelled_on, "the cut did not run"
    assert "opspilot-observer-http" in closed_on
    assert threading.current_thread().name not in closed_on, closed_on
