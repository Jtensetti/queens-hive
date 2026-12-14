"""Return submits an eligible search once, even without a button."""
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from test_access_page import ENGINE, response
from browser import Session
from real_sites import search_probe
from transport import Reply

SITE = "https://library.test/"
INPUT = "<input type=search name=q>"
FORM = '<form id=f action="/find?old=1">' + INPUT + '</form>'


class ImplicitSearch(unittest.TestCase):
    def open(self, markup=FORM, script="", *, policies=(), block=False, site=SITE):
        if script:
            markup += """<script nonce="c2FmZQ==">
                const box=document.querySelector('input'), form=box.form;
                """ + script + "</script>"
        with patch("browser.fetch",return_value=Reply(markup,site,"text/html","","","",bool(policies),policies)):
            session = Session(site,"compatible",ENGINE,block_js=block)
        self.addCleanup(session.close)
        return session, session.render()

    def test_return_in_a_visible_search_uses_only_the_confirmed_value(self):
        for site in (SITE,"https://catalog.test:9443/"):
            with self.subTest(site=site):
                session, page = self.open(FORM+'<input type=password name=p>',site=site,block=True)
                self.assertTrue(page["interactive"])
                self.assertEqual(page["submitTargets"],{})
                field, = [int(n) for n,c in page["controls"].items() if c.get("implicitSearch")]
                expected = site+"find?q=bl%C3%A5+%26+vit%2B%23"
                with patch("browser.fetch",return_value=Reply("<p>Hits</p>",expected,"text/html","","","")) as send:
                    result = session.commit_search(field,"blå & vit+#")
                    self.assertTrue(result["navigated"])
                    self.assertEqual(send.call_args.args[0],expected)
                    self.assertIsNone(send.call_args.kwargs.get("body"))
                    self.assertFalse(session.commit_search(field,"again").get("navigated"))
                    send.assert_called_once()

    def test_input_change_and_cancelable_submit_without_a_click(self):
        session, page = self.open(script="""
            const events=[];
            for(const type of ['input','change','click','submit']){
                document.addEventListener(type,e=>{
                    events.push(type);
                    if(type==='input') setTimeout(()=>document.title+='/timer');
                    if(type==='submit'){
                        e.preventDefault();
                        if(e.submitter===null && e.target===form)
                            document.title=events.join('/')+'/'+box.value;
                    }
                });
            }
        """,policies=("script-src 'nonce-c2FmZQ=='; form-action 'self'",))
        field, = page["controls"]
        with patch("browser.fetch") as send:
            result = session.commit_search(int(field),"books")
            self.assertEqual(result["title"],"input/change/submit/books/timer")
            self.assertEqual(result["scriptErrors"],0)
            send.assert_not_called()

    def test_only_a_script_handled_submit_waits_for_debounced_results(self):
        session, page = self.open(script="""
            form.addEventListener('submit', event => {
                event.preventDefault();
                setTimeout(async () => {
                    document.title = await (await fetch('/api?q='+box.value)).text();
                }, 30);
            });
        """)
        field, = page["controls"]
        response_url = SITE+"api?q=books"
        with patch("browser.fetch", return_value=Reply("Books", response_url,"text/plain","","","")) as send:
            result = session.commit_search(int(field), "books")
        self.assertEqual(result["title"], "Books")
        self.assertFalse(result.get("navigated"))
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], response_url)

        session, page = self.open(script="""
            form.addEventListener('submit', () => setTimeout(()=>document.title='late',200));
        """)
        field, = page["controls"]
        address = SITE+"find?q=books"
        with patch("browser.sleep") as wait, patch("browser.fetch", return_value=Reply(
                "<p>Results</p>", address, "text/html", "", "", "")) as send:
            self.assertTrue(session.commit_search(int(field), "books")["navigated"])
        wait.assert_not_called()
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], address)

    def test_follow_restore_change_follow_with_external_field_and_scripts(self):
        def reply(url, *args, **kwargs):
            parts = urlsplit(url)
            if parts.path in ("/","/find"):
                query = parse_qs(parts.query).get("q",[""])[0]
                markup = '<form id=f action="/find"></form><input type=search name=q form=f>'
                markup += '<script>document.addEventListener("submit",e=>{if(e.submitter!==null)e.preventDefault()})</script>'
                if query:
                    markup += f'<div part="results"><a href="/{query}">{query}</a></div>'
            else:
                title = parts.path.strip("/")
                markup = f"<h1>{title}</h1><title>{title}</title>"
            return Reply(markup,url,"text/html","","","")
        with patch("browser.fetch",side_effect=reply) as send:
            result = search_probe(SITE)
            self.assertTrue(result["implicit_search"] and result["opened"] and result["restored"])
            second = result["second"]
            self.assertTrue(second["implicit_search"] and second["opened"] and second["distinct"])
            self.assertEqual([call.args[0] for call in send.call_args_list],
                             [SITE+step for step in ("","find?q=bibliotek","bibliotek","find?q=bibliotek",
                                                     "find?q=bygglov","bygglov")])

    def test_navigation_error_is_not_a_script_failure(self):
        session, page = self.open(script="form.addEventListener('submit',()=>box.value+='2')")
        field, = page["controls"]
        with patch("browser.fetch",side_effect=TimeoutError) as send:
            with self.assertRaises(TimeoutError):
                session.commit_search(int(field),"books")
            self.assertEqual(send.call_args.args[0],SITE+"find?q=books2")
            self.assertEqual(session.status,"active")

    def test_refuse_ambiguous_sensitive_or_non_search_forms(self):
        extra = ('<button hidden>Go</button>', '<button disabled>Go</button>',
                 '<input type=submit style="display:none">', '<input type=image>',
                 '<input type=hidden name=private value=s>', '<input type=password name=p>',
                 INPUT, '<textarea name=text></textarea>', '<select name=s></select>')
        forms = [FORM.replace(INPUT, INPUT+x) for x in extra]
        forms.extend(FORM.replace(INPUT, x) for x in ('<input type=search>', '<input name=q>',
            '<input type=search name=q readonly>', '<input type=search name=q hidden>',
            '<input type=search name=q style="display:none">', '<fieldset disabled>'+INPUT+'</fieldset>'))
        forms += [FORM+'<button form=f disabled>Elsewhere</button>', FORM+'<input form=f type=hidden name=t>',
                  FORM.replace("id=f","id=f method=post"), FORM.replace("id=f","id=f target=_blank"),
                  FORM.replace("/find","https://else.test/"), FORM.replace("/find","https://www.library.test/"),
                  '<div inert>'+FORM+'</div>', '<meta http-equiv=Content-Security-Policy content="form-action \'none\'">'+FORM]
        for markup in forms:
            with self.subTest(markup=markup):
                session, page = self.open(markup,script="document.oninput=()=>document.title='edited'")
                self.assertFalse(any(c.get("implicitSearch") for c in page["controls"].values()))
                with patch("browser.fetch") as send:
                    field = next(ref for ref,tag,_,_ in session.tree.dom if tag=="input")
                    result = session.commit_search(field,"ignore")
                    self.assertNotEqual(result["title"],"edited")
                    send.assert_not_called()

    def test_revalidate_owner_and_target_after_both_event_phases(self):
        for event in ("input","submit"):
            for action in ("box.remove()", "box.disabled=true", "box.type='password'",
                           "form.setAttribute('action','/other')", "form.setAttribute('method','post')",
                           "form.appendChild(document.createElement('button'))",
                           "box.setAttribute('form','missing')"):
                with self.subTest(event=event,action=action):
                    session, page = self.open(script=f"""
                        document.addEventListener('{event}',()=>{{ {action}; document.title='handled'; }});
                        form.addEventListener('submit',()=>document.title='submitted');
                    """)
                    field, = page["controls"]
                    with patch("browser.fetch") as send:
                        result = session.commit_search(int(field),"books")
                        self.assertEqual(result["title"],"handled")
                        self.assertEqual(result["scriptErrors"],0)
                        send.assert_not_called()
                    session.close()

    def test_redirect_policy_and_access_notice(self):
        for button in (False,True):
            for status in (302,429):
                with self.subTest(button=button,status=status):
                    session, page = self.open(FORM.replace(INPUT,INPUT+'<button>Go</button>') if button else FORM,
                                              policies=("form-action 'self'",))
                    field, = page["controls"]
                    def submit():
                        if button:
                            return session.click(next(iter(page["submitTargets"].values())),{field:"books"})
                        return session.commit_search(int(field),"books")
                    reply = response(status,b'<p>Wait</p><script>fetch("/retry")</script>')
                    if status==302:
                        reply[1].getheader.return_value = "https://other.test/"
                    with patch("transport._exchange",return_value=reply) as exchange:
                        if status==302:
                            with self.assertRaises(ValueError):
                                submit()
                        else:
                            result = submit()
                            self.assertEqual(result["httpStatus"],429)
                            self.assertEqual(result["javascript"],"blocked-http")
                            self.assertIn("Wait",[r["data"] for r in result["runs"]])
                        exchange.assert_called_once()
