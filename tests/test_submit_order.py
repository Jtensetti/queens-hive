"""One button activation includes click and its default form submission."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply

SITE = "https://library.test/"
POLICY = ("script-src 'nonce-c2FmZQ==';connect-src 'self';form-action 'self'",)


class SubmitOrder(unittest.TestCase):
    def activate(self, script, *replies):
        markup = """<title>Initial</title><form action="/find">
            <input type=search name=q><button>Search</button></form>
            <script nonce="c2FmZQ==">
            const form=document.querySelector('form'), button=document.querySelector('button');
            const order=[];
            function log(name){ order.push(name);document.title=order.join(','); }
            """ + script + "</script>"
        initial = Reply(markup,SITE,"text/html","","","",True,POLICY)
        with patch("browser.fetch",side_effect=[initial,*replies]) as network, \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            field, = page["controls"]
            target, = page["submitTargets"].values()
            result = session.click(target,{field:"books"})
            self.assertEqual(result["scriptErrors"],0)
            self.assertEqual(result["javascript"],"active" if not result.get("navigated") else "none")
            self.assertEqual([call.args[0] for call in network.call_args_list],
                             [SITE]+[reply.address for reply in replies])
            return result

    def test_submit_follows_click_before_pending_tasks_and_network_replies(self):
        page = self.activate("""
            button.addEventListener('click',()=>{
                log('click');
                setTimeout(()=>log('timer'));
                requestAnimationFrame(()=>log('frame'));
                fetch('/status').then(()=>log('response'));
            });
            form.addEventListener('submit',e=>{
                e.preventDefault();
                if(e.submitter===button)log('submit');
            });
        """,Reply("ok",SITE+"status","text/plain","","",""))
        self.assertEqual(page["title"],"click,submit,timer,frame,response")
        self.assertFalse(page.get("navigated"))

    def test_activation_does_not_double_timer_or_frame_allowance(self):
        page = self.activate("""
            let timers=0,frames=0;
            function paint(){ document.title=timers+'/'+frames; }
            function loop(){ timers++;paint();setTimeout(loop); }
            function draw(){ frames++;paint();requestAnimationFrame(draw); }
            button.addEventListener('click',()=>{setTimeout(loop);requestAnimationFrame(draw)});
            form.addEventListener('submit',e=>e.preventDefault());
        """)
        self.assertEqual(page["title"],"32/2")

    def test_cancelled_and_removed_controls_still_settle_without_a_submit(self):
        for action in ("e.preventDefault()", "button.remove()", "button.setAttribute('disabled','')",
                       "button.setAttribute('type','button')","button.setAttribute('form','missing')"):
            with self.subTest(action=action):
                page = self.activate("""
                    button.addEventListener('click',e=>{
                        log('click');
                        """ + action + """;
                        setTimeout(()=>log('timer'));
                        fetch('/status').then(()=>log('response'));
                    });
                    form.addEventListener('submit',e=>{e.preventDefault();log('unexpected')});
                """,Reply("ok",SITE+"status","text/plain","","",""))
                self.assertEqual(page["title"],"click,timer,response")
                self.assertFalse(page.get("navigated"))

    def test_click_and_submit_keep_synchronous_edits_for_navigation(self):
        page = self.activate("""
            button.addEventListener('click',()=>form.setAttribute('action','/catalog'));
            form.addEventListener('submit',()=>document.querySelector('input').value+='2');
        """,Reply("<title>Books</title>",SITE+"catalog?q=books2","text/html","","",""))
        self.assertTrue(page["navigated"])
        self.assertEqual(page["title"],"Books")
