"""Network observations remain independent and in the frozen order."""
from http.client import HTTPConnection
from threading import Lock, Event
from unittest.mock import patch, Mock
import unittest

from real_sites import probe, probe_sites


class PublicBatch(unittest.TestCase):
    def test_one_at_a_time_per_origin_unrelated_sites_can_progress(self):
        sites=[("A","https://library.test/a","test"),("B","https://library.test:443/b","test"),
               ("C","https://museum.test/","test")]
        lock, busy, other = Lock(),set(),Event()

        def run(job):
            site,mode = job
            if site[0]=="C":
                other.set()
                return job
            with lock:
                self.assertFalse(busy)
                busy.add(site[0])
            self.assertTrue(other.wait(2))
            with lock:
                busy.remove(site[0])
            return job
        with patch("real_sites.probe",side_effect=run) as call:
            self.assertEqual(probe_sites(sites),[(s,m) for m in ("compatible","hybrid","strict") for s in sites])
            self.assertEqual(call.call_count,9)

    def test_timeout_keeps_headers_phase_without_replaying(self):
        connection=HTTPConnection("library.test")
        self.addCleanup(connection.close)
        connection.sock=Mock()
        connection.sock.makefile.return_value.readline.side_effect=TimeoutError("secret header")
        connection.request("GET","/")
        with patch("browser.fetch",side_effect=lambda *a,**kw:connection.getresponse()) as request:
            row=probe((("A","https://library.test/","stories"),"compatible"))
        self.assertFalse(row["passed"])
        self.assertEqual(row["network_phase"],"headers")
        self.assertNotIn("secret",repr(row))
        request.assert_called_once()
