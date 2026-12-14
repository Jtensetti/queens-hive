"""Simulate delayed response headers without real waiting or network access."""
from email.message import Message
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from transport import InitialConnection, fetch


class FetchTime(unittest.TestCase):
    def delayed(self, delay, *, js=True, after=0):
        now=0
        connection=Mock()
        sock=connection.sock
        sock.group.return_value="x25519"
        sock.version.return_value="TLSv1.3"
        sock.cipher.return_value=("TLS_AES_128_GCM_SHA256",)
        reply=Mock(status=200,headers=Message(),length=None)
        reply.headers["Content-Type"]="text/plain"
        reply.getheader.return_value="identity"
        reply.read1.side_effect=[b"data",b""]

        def create(*args,timeout,**kwargs):
            sock.settimeout(timeout)
            return connection
        def handshake():
            nonlocal now
            now+=after
        def receive():
            nonlocal now
            if delay>sock.settimeout.call_args.args[0]:
                raise TimeoutError("simulated delayed reply")
            now+=delay
            return reply
        connection.connect.side_effect=handshake
        connection.getresponse.side_effect=receive
        with patch("transport.HTTPSConnection",side_effect=create),patch("transport.time.monotonic",side_effect=lambda:now):
            try:
                return fetch("https://example.org/data","compatible",_batch=object(),deadline=8,fetch_api=js).body
            finally:
                self.assertEqual(connection.request.call_count,1)
                connection.close.assert_called_once()

    def test_idle_socket_requires_same_endpoint_trust_and_jar(self):
        initial=InitialConnection()
        self.addCleanup(initial.close)
        key=(object(),"compatible","first.test",443,object())
        for i,value in enumerate((object(),"strict","other.test",444,object())):
            conn=Mock()
            initial.put(key,conn)
            other=key[:i]+(value,)+key[i+1:]
            self.assertIsNone(initial.take(other))
            conn.close.assert_called_once()
        for elapsed,pending,ready in ((1.01,0,[]),(0.1,1,[]),(0.1,0,[object()])):
            conn=Mock()
            conn.sock.pending.return_value=pending
            with patch("transport.time.monotonic",side_effect=[0,elapsed]), \
                    patch("transport.select.select",return_value=(ready,[],[])):
                initial.put(key,conn)
                self.assertIsNone(initial.take(key))
            conn.close.assert_called_once()

    def test_interrupted_reused_fetch_is_not_replayed(self):
        initial=InitialConnection()
        self.addCleanup(initial.close)
        conn=Mock()
        conn.sock.pending.return_value=0
        conn.sock.group.return_value="x25519"
        conn.sock.cipher.return_value=("TLS_AES_128_GCM_SHA256",)
        conn.getresponse.side_effect=ConnectionResetError()
        ctx=object()
        with patch("transport.context",return_value=ctx), patch("transport.HTTPSConnection") as fresh, \
                patch("transport.select.select",return_value=([],[],[])):
            initial.put((ctx,"compatible","library.test",None,None),conn)
            with self.assertRaises(ConnectionResetError):
                fetch("https://library.test/api","compatible",_initial=initial,
                      within=("library.test",443),fetch_api=True)
            conn.request.assert_called_once()
            conn.close.assert_called_once()
            fresh.assert_not_called()

    def test_explicit_bodyless_post_cannot_take_the_initial_get_socket(self):
        initial=Mock()
        with patch("transport.context",return_value=object()), \
                patch("transport._exchange",side_effect=RuntimeError("stop")) as exchange:
            with self.assertRaisesRegex(RuntimeError,"stop"):
                fetch("https://library.test/api","compatible",_initial=initial,
                      within=("library.test",443),fetch_api=True,request_method="POST")
        initial.context.assert_not_called()
        self.assertIsNone(exchange.call_args.args[1])

    def test_slow_fetch_can_use_remaining_time(self):
        self.assertEqual(self.delayed(3.2,after=0.25),"data")

    def test_no_fresh_budget_after_handshake(self):
        with self.assertRaises(TimeoutError):
            self.delayed(6,after=2.2)

    def test_regular_asset_still_has_short_timeout(self):
        with self.assertRaises(TimeoutError):
            self.delayed(3.2,js=False)
