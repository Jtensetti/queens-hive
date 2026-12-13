"""Simulate delayed response headers without real waiting or network access."""
from email.message import Message
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from transport import fetch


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

    def test_slow_fetch_can_use_remaining_time(self):
        self.assertEqual(self.delayed(3.2,after=0.25),"data")

    def test_no_fresh_budget_after_handshake(self):
        with self.assertRaises(TimeoutError):
            self.delayed(6,after=2.2)

    def test_regular_asset_still_has_short_timeout(self):
        with self.assertRaises(TimeoutError):
            self.delayed(3.2,js=False)
