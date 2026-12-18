"""Network observations remain independent and in the frozen order."""
from http.client import HTTPConnection
from threading import Lock, Event
from unittest.mock import patch, Mock
import unittest

from real_sites import probe, probe_sites


class PublicBatch(unittest.TestCase):
    def test_script_file_limit_distinguishes_wire_and_decoded_lower_bounds(self):
        import gzip
        from assets import JS_MEDIA, assets
        from test_script_integrity import response
        base = "https://library.test/"
        for stage,encoding,body,minimum in [
                ("header","identity",b"private"*10,70),
                ("wire","identity",b"private"*10,65),
                ("decoded","gzip",gzip.compress(b"private"*100),65)]:
            record = response(body,encoding=encoding)
            if stage=="header":
                record[1].length = len(body)
            rows = []
            with patch("assets.context",return_value=object()), patch("transport._exchange",return_value=record):
                loaded = assets([(1,"/private")],base,base,"compatible",None,media=JS_MEDIA,
                                count=1,size=64,observations=rows)
            self.assertEqual(loaded,{})
            self.assertEqual(rows[0]["network_phase"],"file-limit")
            limit=rows[0]["limit"]
            self.assertEqual({key:limit[key] for key in ("stage","encoding","minimum_bytes","ceiling")},
                             dict(stage=stage,encoding=encoding,minimum_bytes=minimum,ceiling=64))
            if stage=="decoded":
                self.assertEqual(limit["encoded_bytes"],len(body))
                self.assertLessEqual(1,limit["encoded_consumed_bytes"])
                self.assertLessEqual(limit["encoded_consumed_bytes"],limit["encoded_bytes"])
            else:
                self.assertNotIn("encoded_bytes",limit)
                self.assertNotIn("encoded_consumed_bytes",limit)
            self.assertNotIn("private",repr(rows))

    def test_decoded_limit_does_not_count_uninspected_trailing_bytes(self):
        import gzip
        from assets import JS_MEDIA, assets
        from test_script_integrity import response
        base = "https://library.test/"
        member = gzip.compress(b"x"*65)
        body = member+b"private trailing data"
        rows=[]
        with patch("assets.context",return_value=object()), \
                patch("transport._exchange",return_value=response(body,encoding="gzip")):
            loaded=assets([(1,"/private")],base,base,"compatible",None,media=JS_MEDIA,
                          count=1,size=64,observations=rows)
        self.assertEqual(loaded,{})
        self.assertEqual(rows[0]["network_phase"],"file-limit")
        self.assertEqual(rows[0]["limit"]["encoded_bytes"],len(body))
        self.assertEqual(rows[0]["limit"]["encoded_consumed_bytes"],len(member))
        self.assertNotIn("private",repr(rows))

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

    def test_asset_rejections_keep_only_the_phase(self):
        from assets import assets, JS_MEDIA
        from network_phase import network_phase
        from test_script_integrity import response
        from transport import ResponseRejected

        base = "https://library.test/"
        def observe(expected, body=b"private", known=False, limit=8, **options):
            record = response(body, **options)
            if known:
                record[1].length = len(body)
            rows = []
            with patch("assets.context",return_value=object()), patch("transport._exchange",return_value=record):
                loaded = assets([(1,"/private")],base,base,"compatible",None,media=JS_MEDIA,
                                count=1,size=4,expanded_keys={1},expanded_ceiling=limit,observations=rows)
            self.assertEqual(loaded, {})
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["network_phase"], expected)
            self.assertNotIn("private",repr(rows))

        for known in [False, True]:
            observe("shared-limit",known=known)
            observe("file-limit",known=known,limit=4)
        observe("media-type",media="text/private")
        observe("status",status=403)
        observe("encoding",encoding="private")
        observe("compressed",encoding="gzip",body=b"bad")
        self.assertEqual(network_phase(ResponseRejected("private","private")), "unknown")
