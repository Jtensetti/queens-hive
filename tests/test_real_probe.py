"""The live search observer must exercise links and never count unrelated menus."""
from http.client import HTTPConnection, HTTPResponse
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0,str(Path(__file__).parent))
from real_sites import address_has_query, probe, search_probe
from browser import navigation_error
from transport import Reply


class SearchObserver(unittest.TestCase):
    def test_fragment_query_requires_one_exact_decoded_value(self):
        self.assertTrue(address_has_query(
            "https://example.org/results#?renamed=bibliotek", "original", "bibliotek",
            allow_rewritten_name=True))
        self.assertFalse(address_has_query(
            "https://example.org/results#?renamed=mitt-bibliotek", "original", "bibliotek",
            allow_rewritten_name=True))
        self.assertFalse(address_has_query(
            "https://example.org/results#?renamed=bibliotek&renamed=bibliotek",
            "original", "bibliotek", allow_rewritten_name=True))

    def simulate(self, results, timeout=None, deny_at=None):
        def reply(url,*args,**kwargs):
            parts=urlsplit(url)
            if parts.path=="/":
                query=parse_qs(parts.query)["s"][0]
                if query == timeout:
                    raise TimeoutError("private query string")
                hit=f'<a href="/{query}/">{query.title()}</a>'
                html=f"""<header>{hit}</header><form><input type="search" name="s" value="{query}">
                    <button>Search</button></form>
                    <div part="results">{hit if results else ""}</div>"""
            else:
                title=parts.path.strip("/").title()
                html=f"<title>{title}</title><h1>{title}</h1>"
            status = 429 if network.call_count == deny_at else 200
            return Reply(html,url,"text/html","","","",status=status)
        with patch("browser.fetch",side_effect=reply) as network:
            result=search_probe()
            if timeout is None and deny_at is None:
                self.assertNotIn("error",result)
            return result,[urlsplit(c.args[0]).path for c in network.call_args_list]

    def test_follow_restore_change_follow(self):
        result,visits=self.simulate(True)
        self.assertEqual(visits,["/","/bibliotek/","/","/","/bygglov/"])
        self.assertEqual(result["matches"],1)
        self.assertTrue(result["opened"] and result["restored"])
        second=result["second"]
        self.assertTrue(second["opened"] and second["distinct"] and second["address_updated"])

    def test_timeout_keeps_completed_steps_and_drops_server_text(self):
        result,visits=self.simulate(True,timeout="bygglov")
        self.assertEqual(visits,["/","/bibliotek/","/","/"])
        self.assertTrue(result["restored"])
        self.assertEqual(result["error"],"TimeoutError")
        self.assertEqual(result["failed_stage"],"second_results")
        self.assertEqual(list(result["stages_ms"]),["first_results","first_article","back","second_results"])
        self.assertNotIn("private",repr(result))
        self.assertNotIn("network_phase",result)

    def test_stop_on_http_error_even_with_matching_results_or_article(self):
        for index,step in enumerate(("first_results","first_article","back","second_results","second_article"),1):
            with self.subTest(step=step):
                result,visits=self.simulate(True,deny_at=index)
                self.assertEqual(len(visits),index)
                self.assertEqual(result["httpStatus"],429)
                self.assertEqual(result["failed_stage"],step)
                self.assertFalse(result.get("second",{}).get("opened"))

    def test_navigation_links_are_not_results(self):
        result,visits=self.simulate(False)
        self.assertEqual(visits,["/"])
        self.assertEqual(result["matches"],0)
        self.assertFalse(result["opened"])

    def test_submit_from_home_and_ignore_matching_news(self):
        def reply(url,*args,**kwargs):
            parts=urlsplit(url)
            self.assertEqual(parts.hostname,"example.org")
            if parts.path=="/" or parts.path=="/search":
                phrase=parse_qs(parts.query).get("query",[""])[0]
                html="""<form action="/search"><input type="search" name="query">
                     <button>Search</button></form>
                     <ul class="news"><li><a href="/bibliotek-news">Bibliotek</a></li></ul>"""
                if phrase:
                    html+=f'<ol class="site-search-results"><li><a href="/{phrase}">{phrase}</a></li></ol>'
            else:
                heading=parts.path.strip("/")
                html=f"<title>{heading}</title><h1>{heading}</h1>"
            return Reply(html,url,"text/html","","","")
        with patch("browser.fetch",side_effect=reply) as network:
            result=search_probe("https://example.org/")
        self.assertTrue(result["address_updated"] and result["opened"] and result["restored"])
        self.assertTrue(result["second"]["opened"] and result["second"]["distinct"])
        self.assertEqual(list(result["stages_ms"]),
                         ["home","first_results","first_article","back","second_results","second_article"])
        self.assertTrue(all(ms >= 0 for ms in result["stages_ms"].values()))
        self.assertNotIn("failed_stage",result)
        self.assertEqual([urlsplit(c.args[0]).path for c in network.call_args_list],
                         ["/","/search","/bibliotek","/search","/search","/bygglov"])

    def test_submit_accepts_exact_query_in_a_script_rewritten_fragment(self):
        home = "https://example.org/"
        destination = "https://example.org/results#?cludoquery=bibliotek"

        def reply(url, *args, **kwargs):
            if url == home:
                return Reply("""
                    <form action=/fallback><input type=search name=searchrequest>
                      <button>Sök</button></form>
                    <script>
                    const input=document.querySelector('input');
                    document.querySelector('button').addEventListener('click',event=>{
                      location.href='/results#?cludoquery='+encodeURIComponent(input.value);
                      event.preventDefault();
                    });
                    </script>
                """, url, "text/html", "", "", "")
            self.assertEqual(url, destination)
            return Reply("<h1>117 resultat</h1>", url, "text/html", "", "", "")

        with patch("browser.fetch", side_effect=reply) as network:
            result = search_probe(home)

        self.assertTrue(result["address_updated"], result)
        self.assertFalse(result["opened"])
        self.assertEqual([call.args[0] for call in network.call_args_list], [home, destination])

    def test_fetch_observations_follow_query_without_repeating_back(self):
        def reply(url,*args,**kwargs):
            parts=urlsplit(url)
            if kwargs.get("fetch_api"):
                return Reply("private body",url,"text/plain","","","",status=next(statuses))
            if parts.path=="/":
                phrase=parse_qs(parts.query)["s"][0]
                html=f"""<form><input type="search" name="s" value="{phrase}">
                    <button>Search</button></form>
                    <div part="results"><a href="/{phrase}">{phrase}</a></div>
                    <script>fetch('/private-load');</script>"""
                if ajax:
                    html+="""<script>
                    document.querySelector("form").addEventListener("submit",e=>{
                        e.preventDefault();
                        const q=document.querySelector("input").value;
                        history.replaceState(null,"","?s="+q);
                        document.querySelector("a").textContent=q;
                        document.querySelector("a").href="/"+q;
                        fetch("/private-submit");
                    });
                    </script>"""
            else:
                heading=parts.path.strip("/")
                html=f"<title>{heading}</title><h1>{heading}</h1>"
            return Reply(html,url,"text/html","","","")

        for ajax in (False,True):
            statuses=iter([200,201,202])
            with self.subTest(ajax=ajax), patch("browser.fetch",side_effect=reply):
                result=search_probe()
                self.assertTrue(result["restored"] and result["second"]["distinct"])
                self.assertEqual([r["status"] for r in result["fetch_observations"]],[200])
                self.assertEqual([r["status"] for r in result["second"]["fetch_observations"]],[202])
                first=result["fetch_observations"][0]
                self.assertEqual({key:first[key] for key in (
                    "method","origin_relation","request_headers","has_body",
                    "response_type","response_size","redirected")},{
                        "method":"GET","origin_relation":"same-origin","request_headers":[],
                        "has_body":False,"response_type":"text","response_size":"1-1024",
                        "redirected":False,
                    })
                self.assertNotIn("private",repr(result))

    def test_no_post_to_search_like_forms(self):
        url="https://example.org/"
        html='<form method="post"><input type="search" name="q"><button>Submit</button></form>'
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")) as network:
            self.assertEqual(search_probe(url)["error"],"MissingSearchControl")
            self.assertEqual(network.call_count,1)


class FailureReport(unittest.TestCase):
    def test_failed_card_check_reports_private_fetch_timing(self):
        url="https://example.org/"
        html="<p>Waiting</p><script>fetch('/private?q=token').catch(()=>{});</script>"
        document=Reply(html,url,"text/html","","","")
        with patch("browser.fetch",side_effect=[document,TimeoutError("private message")]):
            result=probe((("Cards",url,"heroes"),"compatible"))
        self.assertFalse(result["passed"])
        self.assertIn("Fetched cards missing",result["error"])
        observation,=result["fetch_observations"]
        self.assertEqual(set(observation),{"id","ms","error","network_phase"})
        self.assertEqual(observation["error"],"TimeoutError")
        self.assertEqual(observation["network_phase"],"unknown")
        self.assertGreaterEqual(observation["ms"],0)
        self.assertNotIn("private",repr(result))

    def test_denial_is_not_a_passing_site(self):
        url="https://example.org/"
        html='<a href="/rfc2606">Example domain</a>'
        for status in (200,403,429):
            with self.subTest(status=status), patch("browser.fetch",return_value=Reply(
                    html,url,"text/html","","","",status=status)):
                result=probe((("Example",url,"reference"),"compatible"))
                self.assertEqual(result["passed"],status==200)
                if status>=400:
                    self.assertIn(f"HTTP {status}",result["error"])

    def test_connect_timeout_before_tls(self):
        import socket
        target=("127.0.0.1",443)
        address=(socket.AF_INET,socket.SOCK_STREAM,0,"",target)
        with patch("socket.getaddrinfo",return_value=[address]), patch("socket.socket") as sock:
            sock.return_value.connect.side_effect=TimeoutError("secret target")
            with patch("browser.fetch",side_effect=lambda *a,**kw: socket.create_connection(target)):
                result=search_probe("https://example.org/")
        self.assertEqual(result["network_phase"],"connect")
        self.assertNotIn("secret",repr(result))

    def test_handshake_is_not_a_response_read(self):
        from ssl import MemoryBIO, SSLContext, PROTOCOL_TLS_CLIENT
        client=SSLContext(PROTOCOL_TLS_CLIENT).wrap_bio(MemoryBIO(), MemoryBIO(),server_hostname="localhost")
        with patch("browser.fetch",side_effect=lambda *a,**kw: client.do_handshake()):
            result=search_probe("https://example.org/")
        self.assertEqual(result["error"],"SSLWantReadError")
        self.assertEqual(result["network_phase"],"tls")

    def test_socket_read_identifies_headers_or_body(self):
        # Both failures end in the same simulated socket. Distinguish the
        # operations using the stdlib call stack without opening a connection.
        for phase in ("headers","body"):
            with self.subTest(phase=phase):
                sock=Mock()
                stream=sock.makefile.return_value=Mock(wraps=BytesIO(
                    b"HTTP/1.1 200 OK\r\nContent-Length: 42\r\n\r\n"))
                if phase=="headers":
                    stream.readline.side_effect=TimeoutError("secret header")
                    conn=HTTPConnection("example.org")
                    self.addCleanup(conn.close)
                    conn.sock=sock
                    conn.request("GET","/")
                    read=conn.getresponse
                else:
                    stream.read1.side_effect=TimeoutError("secret body")
                    response=HTTPResponse(sock)
                    self.addCleanup(response.close)
                    response.begin()
                    read=response.read1
                def failed_navigation(*args,**kwargs):
                    try:
                        return read()
                    except TimeoutError as error:
                        self.assertEqual(navigation_error(error),f"Tidsgränsen nåddes ({phase})")
                        raise
                with patch("browser.fetch",side_effect=failed_navigation) as send:
                    result=search_probe("https://example.org/")
                send.assert_called_once()
                self.assertEqual(result["error"],"TimeoutError")
                self.assertEqual(result["failed_stage"],"home")
                self.assertEqual(result["network_phase"],phase)
                self.assertNotIn("secret",repr(result))

    def test_script_failures_counted_by_execution_order(self):
        from document import Document
        from script import Realm, ScriptPlan
        from real_sites import ROOT
        import os
        engine=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
        url="https://library.test/"
        tree=Document(url)
        tree.feed("<p>Test</p>")
        tree.close()
        sources=ScriptPlan()
        sources.extend([("s","throw Error('private data')"),("s","1+1"),("s","throw 42")])
        sources.execution={
            1:{"candidate":7,"kind":"s","external":True,"phase":"retained"},
            3:{"candidate":9,"kind":"s","external":False,"phase":"transient"},
        }
        realm=Realm(engine,url,tree,sources)
        self.addCleanup(realm.close)
        self.assertEqual(realm.errors,2)
        self.assertEqual(realm.failed_sources,[1,3])
        self.assertEqual(realm.failed_source_details,[
            {"source":1,"kind":"s","failure":"exception","candidate":7,
             "external":True,"phase":"retained"},
            {"source":3,"kind":"s","failure":"exception","candidate":9,
             "external":False,"phase":"transient"},
        ])
        self.assertNotIn("private data",repr(realm.failed_source_details))


class MediaEntry(unittest.TestCase):
    def test_redirect_failure_retains_only_the_reason_and_count(self):
        from transport import RedirectError
        from real_sites import media_entry
        for reason,count in (("limit",6),("missing",1)):
            with patch("browser.fetch",side_effect=RedirectError(reason,count)):
                self.assertEqual(media_entry("https://example.test/"),dict(error="RedirectError",
                    redirect_reason=reason,redirect_count=count,playback_verified=False))

    def test_watch_is_a_separate_control_only_after_verified_navigation(self):
        from real_sites import media_probes
        ok=dict(http=200,redirected=False,site_action=True)
        for changes in ({},{"http":403},{"redirected":True},{"site_action":False}):
            for entry,results in ((ok|changes,ok),(ok,ok|changes)):
                with self.subTest(entry=entry,results=results):
                    calls=[]
                    def visit(url,**options):
                        calls.append((url,options))
                        if len(calls)==1:
                            return dict(entry,site_results=results.copy())
                        return dict(controls=1,playback_verified=False)
                    with patch("real_sites.media_entry",side_effect=visit):
                        rows=media_probes()
                    self.assertEqual(len(calls),3 if changes else 4)
                    self.assertEqual(calls[-2],("https://www.pornhub.com/",{"first_card":False}))
                    self.assertEqual(calls[-1],("https://open.spotify.com/",{}))
                    self.assertIn("spotify",rows)
                    self.assertNotIn("watch_control",rows["youtube"]["site_results"])
                    if changes:
                        self.assertNotIn("watch_control",rows["youtube"])
                    else:
                        self.assertEqual(calls[1],("https://www.youtube.com/watch?v=aqz-KE-bpKQ",{}))
                        self.assertFalse(rows["youtube"]["watch_control"]["playback_verified"])

    def test_report_script_slot_pressure_without_contents_or_new_requests(self):
        from real_sites import media_entry
        from script import MAX_SCRIPT_COMMANDS
        url="https://library.test/"
        html=('<script>/* private */</script>' + '<script>1</script>'*(MAX_SCRIPT_COMMANDS-1)
              + '<script src="https://else.test/private"></script>'*2)
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), patch("assets.fetch") as load:
            row=media_entry(url)
            load.assert_not_called()
        self.assertEqual((row["inert_inline"],row["omitted_script_events"],row["resource_events"]["error"]),(1,1,1))
        self.assertNotIn("private",repr(row))

    def test_media_entry_reports_only_fixed_css_projection_counts(self):
        from real_sites import media_entry
        url="https://library.test/"
        html=("<style>main{display:grid;color:#123456}.missing{font-weight:bold}</style>"
              "<main>private page text</main>")
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")) as network, \
                patch("assets.fetch") as load:
            row=media_entry(url)
            network.assert_called_once()
            load.assert_not_called()
        self.assertEqual(row["style_resources"],{
            "initial":0,"ready":0,"admitted":0,"loaded":0,"failed":0,
        })
        self.assertTrue(all(type(value) is int for value in row["style_resources"].values()))
        self.assertEqual(row["style_projection"],{
            "source_rules":2,
            "emitted_rules":1,
            "emitted_declarations":2,
        })
        self.assertEqual(set(row["style_projection"]),{
            "source_rules","emitted_rules","emitted_declarations",
        })
        self.assertNotIn("private",repr(row))
        self.assertNotIn("123456",repr(row))

    def test_media_entry_classifies_stylesheet_origins_without_requesting_them(self):
        from real_sites import media_entry
        url="https://library.test/"
        links=[]
        for i in range(11):
            capability=(' crossorigin="anonymous"' if i in (0,2) else '')
            capability+=(' integrity="sha256-private"' if i in (1,2) else '')
            # Keep the diagnostic fixture outside the product's new CORS CSS
            # path so this test can still prove that counting alone adds no
            # requests. The type value is fixed and its contents stay private.
            links.append('''<link rel="stylesheet" type="text/plain" href="https://else.test/private%d.css"%s>'''%
                         (i,capability))
        html=("".join(links) +
              '''<script>document.addEventListener("DOMContentLoaded",()=>{})</script>''')
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), \
                patch("assets.fetch") as load:
            row=media_entry(url)
            load.assert_not_called()
        self.assertEqual(row["style_sources"],{
            "missing":0,"same_origin":0,"cross_origin":11,"data":0,"invalid":0,
        })
        self.assertEqual(row["style_resources"],{
            "initial":11,"ready":11,"admitted":0,"loaded":0,"failed":0,
        })
        self.assertEqual(row["cross_origin_style_capabilities"],{
            "cross_origin":11,"anonymous":2,"sri":2,"anonymous_and_sri":1,
        })
        self.assertEqual(set(row["style_sources"]),{
            "missing","same_origin","cross_origin","data","invalid",
        })
        self.assertNotIn("private",repr(row))

    def test_omitted_resources_count_matching_listeners_without_running_page_code(self):
        from real_sites import media_entry
        from script import MAX_SCRIPT_COMMANDS
        url="https://library.test/"
        blocked='<script src="https://else.test/private"></script>'
        prefix=blocked*2+'<script>1</script>'*(MAX_SCRIPT_COMMANDS-1)
        for code,expected in [
                ("s.onerror=fail;s.addEventListener('error',fail)",1),
                ("document.addEventListener('error',fail,true)",2),
                ("window.addEventListener('error',fail,true)",2),
                ("document.addEventListener('error',fail);s.onload=fail",0),
                ("Object.defineProperty(s,'onerror',{get:fail})",0),
                ("s.addEventListener('error',fail);s.removeEventListener('error',fail)",0),
                ("document.addEventListener('DOMContentLoaded',()=>s.onerror=fail)",0)]:
            html=prefix+"<script>const s=document.querySelector('script'),fail=()=>{throw 1};"+code+"</script>"
            with self.subTest(code=code), patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), patch("assets.fetch") as load:
                row=media_entry(url)
                load.assert_not_called()
                self.assertEqual((row["omitted_script_events"],row["omitted_with_listener_at_ready"],
                                  row["resource_events"]["error"],row["errors"]),(2,expected,0,0))
                self.assertNotIn("private",repr(row))

    def test_omitted_load_checks_the_connected_target_even_after_a_shared_fetch(self):
        from real_sites import media_entry
        from script import MAX_SCRIPT_COMMANDS
        url="https://library.test/"
        html=('<script src="/shared"></script>'*2 + '<script>1</script>'*(MAX_SCRIPT_COMMANDS-3)
              + """<script>document.addEventListener("load",()=>{throw 1},true);
                 document.querySelector("script").remove()</script>""")
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), \
                patch("assets.fetch",return_value=Reply("1",url+"shared","text/javascript","","","")) as load:
            row=media_entry(url)
            self.assertEqual(load.call_count,1)
        self.assertEqual((row["omitted_script_events"],row["omitted_with_listener_at_ready"],
                          row["resource_events"]["load"],row["errors"]),(2,1,0,0))

    def test_count_only_dispatched_empty_source_errors(self):
        from real_sites import media_entry
        url="https://example.test/"
        html="""<video><source src=""><source src="private.mp4"><source></video>
                <script>document.querySelector("source").onerror=()=>document.title="private";</script>"""
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), patch("media.fetch") as film:
            row=media_entry(url)
            self.assertEqual((row["empty_source_errors"],row["controls"],row["playback_verified"]),(1,1,False))
            self.assertNotIn("private",repr(row))
            film.assert_not_called()

    def test_loaded_fragment_alias_count_excludes_repeats_queries_and_denials(self):
        from real_sites import media_entry
        url="https://library.test/"
        html=''.join(f'<img src="{ref}">' for ref in (
            "pic.png#private","pic.png#private","/pic.png#second","pic.png?q=private#second",
            "https://blocked.test/pic.png#a","https://blocked.test/pic.png#b"))
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","",True,("img-src 'self'",))), \
                patch("assets.fetch",return_value=Reply(b"pic",url,"image/png","","","")) as send:
            row=media_entry(url)
        self.assertEqual((send.call_count,row["loaded_images"],row["loaded_fragment_aliases"]),(2,4,1))
        for secret in ("pic.png","private","second","blocked.test"):
            self.assertNotIn(secret,repr(row))

    def test_denied_image_responses_are_counted_without_recording_the_request(self):
        from real_sites import media_entry
        from test_script_integrity import response
        url="https://example.test/"
        html='<img src="private.png"><img src="private.png"><img src="second.png">'
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), \
                patch("transport._exchange",side_effect=[response(b"private",status=s) for s in (403,404)]) as send:
            row=media_entry(url)
        self.assertEqual(send.call_count,2)
        self.assertEqual(row["image_fetch"]["denied_statuses"],{"403":1,"404":1})
        self.assertEqual(row["image_fetch"]["failures"],{"status":2})
        self.assertEqual(row["loaded_images"],0)
        self.assertNotIn("private",repr(row))

    def test_progressive_image_requests_only_report_fixed_outcomes(self):
        from real_sites import media_entry
        from transport import ResponseRejected
        url="https://example.test/"
        html="""<a href="/private"><img src="first.png"></a><a href="/two"><img src="first.png"></a>
                <a href="/three"><img src="second.png"></a><img src="third.png"><img src="private.png">
                <img hidden src="secret.png">"""
        def image(address, *args, **options):
            if address.endswith("first.png"):
                return Reply(b"private",address,"image/png","","","")
            if address.endswith("second.png"):
                raise TimeoutError("private")
            raise ResponseRejected("media-type","private")
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), \
                patch("assets.fetch",side_effect=image) as download, \
                patch("assets.monotonic",return_value=10):
            row=media_entry(url)
        self.assertEqual(download.call_count,4)
        self.assertTrue(all(call.kwargs["deadline"]==18 for call in download.call_args_list))
        self.assertEqual(row["image_fetch"],{"requests":4,"http_200":1,"progressive":True,"denied_statuses":{},
                                             "failures":{"timeout":1,"media-type":2}})
        self.assertEqual((row["cached_images"],row["loaded_images"]),(1,2))
        self.assertEqual((row["linked_images"],row["distinct_linked_sources"],
                          row["distinct_loaded_destinations"],row["missing_linked_images"]),(2,1,2,1))
        for secret in ("private","first.png","example.test","secret.png"):
            self.assertNotIn(secret,repr(row))

    def test_parser_counts_survive_nonce_removal_without_saving_tokens_or_errors(self):
        from real_sites import media_entry
        url="https://example.test/"
        html='<script nonce="cHJpdmF0ZQ==">throw Error("private")</script>'
        policy="require-trusted-types-for 'script'; script-src 'nonce-cHJpdmF0ZQ=='"
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","",True,(policy,))):
            row=media_entry(url)
        self.assertEqual((row["parser_nonce_scripts"],row["nonce_scripts"]),(1,0))
        self.assertEqual((row["script_commands"],row["failed_commands"]),(1,[1]))
        self.assertNotIn("cHJpdmF0ZQ",str(row))
        self.assertNotIn("private",str(row))

    def test_script_fetch_miss_is_technical_only(self):
        from real_sites import media_entry
        url="https://example.test/"
        html='<script src="/private.js"></script><script>noSuchPrivateGlobal()</script>'
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), \
                patch("assets.fetch",side_effect=TimeoutError("private")):
            row=media_entry(url)
        self.assertEqual(row["script_misses"][0]["error"],"TimeoutError")
        self.assertEqual(row["failures"][0]["category"],"reference")
        self.assertNotIn("private",repr(row).lower())

    def test_cross_origin_script_capabilities_are_content_free(self):
        from real_sites import media_entry
        url="https://example.test/"
        html='''<script src="/same.js"></script>
            <script src="https://private.test/ordinary.js"></script>
            <script crossorigin src="https://private.test/empty.js"></script>
            <script crossorigin="anonymous" src="https://private.test/anonymous.js"></script>
            <script crossorigin="use-credentials" src="https://private.test/credentialed.js"></script>
            <script integrity="sha256-cHJpdmF0ZQ==" src="https://private.test/integrity.js"></script>
            <script crossorigin="anonymous" integrity="sha256-cHJpdmF0ZQ=="
                    src="https://private.test/both.js"></script>
            <script type="module" crossorigin="anonymous" src="https://private.test/module.js"></script>
            <template><script crossorigin="anonymous" integrity="sha256-cHJpdmF0ZQ=="
                    src="https://private.test/template.js"></script></template>'''
        reply=Reply(html,url,"text/html","","","",True,("script-src 'none'",))
        with patch("browser.fetch",return_value=reply),patch("assets.fetch") as network:
            row=media_entry(url)
        network.assert_not_called()
        self.assertEqual(row["script_requests"],0)
        self.assertEqual(row["cross_origin_script_capabilities"],dict(
            classic_cross_origin=6,anonymous=3,sri=2,anonymous_and_sri=1))
        for secret in ("private.test","ordinary.js","cHJpdmF0ZQ","same.js"):
            self.assertNotIn(secret,repr(row))

    def test_distinguishes_policy_layout_and_source_without_recording_values(self):
        from real_sites import media_entry
        url="https://example.test/"
        html="""<img hidden src="private.png"><img src="//private.test/x">
                <img src="data:image/png;base64,private"><img srcset="private.png 100w">
                <script nonce="private">throw 1</script>"""
        policy="require-trusted-types-for 'script'; trusted-types private; private-unknown value"
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","",True,(policy,))), \
                patch("assets.fetch") as network:
            row=media_entry(url)
        network.assert_not_called()
        self.assertNotIn("private",str(row))
        self.assertEqual(row["policy_obstacles"],["require-trusted-types-for","trusted-types","unknown"])
        self.assertEqual(row["image_sources"],dict(same_origin=1,cross_origin=1,missing=1,data=1,invalid=0))
        self.assertEqual((row["image_nodes"],row["image_runs"],row["loaded_images"]),(4,3,0))
        self.assertEqual(row["javascript"],"blocked-csp")

    def test_only_aggregate_data_survives(self):
        from real_sites import media_entry
        url="https://example.test/"
        body=('''<title>private</title><p>private</p><video src="private.mp4"></video>
                 <audio src="private.mp3"></audio><audio><source src="second-private.mp3"></audio>''')
        with patch("browser.fetch",return_value=Reply(body,url,"text/html","","","")), patch("media.fetch") as film:
            row=media_entry(url)
            self.assertEqual((row["videos"],row["controls"],row["playback_verified"]),(1,1,False))
            self.assertEqual(row["audios"],2)
            self.assertEqual(row["audio_controls"],0)
            self.assertEqual(row["audio_sources"],dict(
                direct=dict(missing=1,same_origin=1,cross_origin=0,data=0,invalid=0),
                children=dict(missing=0,same_origin=1,cross_origin=0,data=0,invalid=0),
                click_listeners=0))
            self.assertNotIn("private",str(row))
            film.assert_not_called()
        with patch("browser.fetch",side_effect=TimeoutError("private")):
            self.assertEqual(media_entry(url),{"error":"TimeoutError","playback_verified":False})

    def test_audio_control_is_not_a_video_or_evidence_of_playback(self):
        from real_sites import media_entry
        url="https://example.test/"
        html='<audio controls aria-label="private" src="private.m4a"></audio>'
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")), patch("media.fetch") as film:
            row=media_entry(url)
        self.assertEqual((row["audio_controls"],row["controls"],row["playback_verified"]),(1,0,False))
        self.assertNotIn("private",str(row))
        film.assert_not_called()


class FirstCardDiagnostics(unittest.TestCase):
    def probe(self, entry):
        from real_sites import media_entry
        home="https://www.pornhub.com/"
        target=home+"view_video.php?viewkey=test_private"
        def reply(url,*a,**kw):
            if url==home:
                return Reply(entry,url,"text/html","","","")
            self.assertEqual(url,target)
            return Reply('<title>private</title><video src="private.mp4"></video>',url,"text/html","","","")
        with patch("browser.fetch",side_effect=reply) as fetch,patch("media.fetch") as film:
            row=media_entry(home, first_card=True)
            self.assertNotIn("private",repr(row))
            film.assert_not_called()
            return row["first_card"],fetch.call_count

    def test_only_first_rendered_card_is_measured_without_its_contents(self):
        row,count=self.probe('<a href="/view_video.php?viewkey=test_private">private</a>'
                             '<a href="/view_video.php?viewkey=second">second</a>')
        self.assertEqual((count,row["http"],row["videos"],row["controls"],row["playback_verified"]),(2,200,1,1,False))

    def test_first_card_forwards_only_fixed_script_capability_counts(self):
        from real_sites import first_card_probe
        capabilities=dict(classic_cross_origin=1,anonymous=1,sri=0,anonymous_and_sri=0)
        page=dict(address="https://www.pornhub.com/",title="",runs=[
            dict(kind="text",data="",href="https://www.pornhub.com/view_video.php?viewkey=test")])
        row=dict(http=200,redirected=False)
        with patch("real_sites.media_entry",return_value=dict(
                http=200,cross_origin_script_capabilities=capabilities,playback_verified=False)):
            result=first_card_probe(page,row)
        self.assertEqual(result["cross_origin_script_capabilities"],capabilities)

    def test_no_retry_or_access_actions(self):
        for before in ('<p>Verify your age</p>','<p>Sign in to continue</p>',
                       '<a href="/view_video.php?viewkey=bad&amp;x=private">one</a>'):
            row,count=self.probe(before+'<a href="/view_video.php?viewkey=test_private">two</a>')
            self.assertEqual(count,1)
            self.assertIn(row["stop"],("access","ineligible"))

    def test_video_source_diagnostics_use_fixed_buckets_only(self):
        from real_sites import media_entry
        home="https://example.test/"
        html="""<video></video><video src=""></video><video src="blob:private"></video>
            <video><source src="https://private.test/private.mp4"><source type="video/mp4" src="/private"></video>
            <video src="/private.m3u8"></video><video src="/private.mp4" hidden></video>
            <script>document.querySelector("video").addEventListener("click",()=>{});</script>"""
        for policies in ((),("media-src 'none'",)):
            reply=Reply(html,home,"text/html","","","",bool(policies),policies)
            with patch("browser.fetch",return_value=reply),patch("media.fetch") as film:
                row=media_entry(home)
                film.assert_not_called()
            self.assertNotIn("private",repr(row))
            sources=row["video_sources"]
            self.assertEqual(sources["click_listeners"],1)
            self.assertEqual(sources["direct"],{"absent":2,"empty":1,"blob":1,"same-stream":1,"same-mp4":1})
            self.assertEqual(sources["children"],{"cross-mp4":1,"same-mp4":1})
            self.assertEqual((sources["eligible"],row["controls"]),(0,0) if policies else (2,1))
