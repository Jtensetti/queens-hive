"""Initial child styles share the frame's credentialless network budget."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import FrameContext, Session
from document import Document
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
SITE = "https://library.test:8080/index.html"
FRAME = "https://library.test:8080/frame"
ORIGIN = ("library.test",8080)


class FrameStyles(unittest.TestCase):
    def open(self,parent_source,child,resources=None,*,jar=None):
        parent = Reply(parent_source,SITE,"text/html","","","")
        resources = resources or {}
        calls = []

        def send(url,*args,**kwargs):
            calls.append((url,kwargs))
            if len(calls)==1:
                result = parent
            elif len(calls)==2:
                result = child
            else:
                result = resources[url]
                if isinstance(result,BaseException):
                    raise result
            policy = kwargs.get("response_policy")
            if policy is not None and not policy(
                    result.address,result.policies,result.frame_options):
                raise PermissionError("blocked from response headers")
            return result

        with patch("browser.fetch",side_effect=send):
            session = Session(SITE,"strict",ENGINE,jar=jar)
        self.addCleanup(session.close)
        return session,calls

    @staticmethod
    def child_text(page,value="child"):
        surface, = page["frames"].values()
        return next(row for row in surface["runs"]
                    if row["kind"]=="text" and row["data"]==value)

    def test_same_origin_css_is_credentialless_painted_and_uses_frame_deadline(self):
        href = "https://library.test:8080/assets/child.css"
        source = ('<link rel="stylesheet" href="/assets/child.css">'
                  '<p>child</p><img src="/not-loaded.png" alt="image">')
        child = Reply(source,FRAME,"text/html","","","")
        css_text = 'p{color:#123456;background-image:url("/not-loaded.svg")} @import "/not-loaded.css";'
        css = Reply(css_text,href,"text/css","","","",resource_bytes=len(css_text))
        class ParentJar:
            @staticmethod
            def drain():
                return []
        parent_jar = ParentJar()

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css},jar=parent_jar)
        self.assertEqual([url for url,_ in calls],[SITE,FRAME,href])
        frame_options,style_options = calls[1][1],calls[2][1]
        self.assertIsNone(frame_options["jar"])
        self.assertIsNone(style_options["jar"])
        self.assertEqual(style_options["within"],ORIGIN)
        self.assertEqual(style_options["media_types"],("text/css",))
        self.assertEqual(style_options["max_bytes"],256*1024)
        self.assertEqual(style_options["deadline"],frame_options["deadline"])
        self.assertIs(style_options["allow_redirects"],False)
        self.assertEqual(session._frame_request_count,2)
        self.assertEqual(session._frame_bytes,len(source.encode())+len(css_text.encode()))
        self.assertEqual(session.child_frame.style_loads,[{
            "id":1,"status":200,"bytes":len(css_text.encode())}])

        page = session.render()
        self.assertEqual(self.child_text(page)["color"].lower(),"#123456")
        surface, = page["frames"].values()
        self.assertTrue(all(row.get("image","")=="" for row in surface["runs"]
                            if row["kind"]=="image"))
        self.assertEqual(len(calls),3)

    def test_child_csp_is_bound_to_the_initial_style_url(self):
        href = "https://library.test:8080/assets/child.css"
        policy = ("frame-ancestors 'self'; "
                  "style-src-elem https://library.test:8080/assets/ 'unsafe-inline'; "
                  "style-src-attr 'unsafe-inline'")
        child = Reply('<link rel="stylesheet" href="/assets/child.css"><p>child</p>',
                      FRAME,"text/html","","","",True,(policy,))
        css = Reply("p{color:#112233}",href,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css})
        admitted = calls[2][1]["url_policy"]
        self.assertIs(admitted(href),True)
        self.assertIs(admitted("https://library.test:8080/assets/redirect.css"),True)
        self.assertIs(admitted("https://library.test:8080/outside.css"),False)
        self.assertIs(admitted("https://elsewhere.test/assets/child.css"),False)
        self.assertEqual(self.child_text(session.render())["color"].lower(),"#112233")

    def test_redirected_stylesheet_body_is_never_applied(self):
        href = "https://library.test:8080/child.css"
        final = "https://library.test:8080/final.css"
        source = '<link rel="stylesheet" href="/child.css"><p>child</p>'
        child = Reply(source,FRAME,"text/html","","","")
        redirected = Reply("p{color:#123456}",final,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:redirected})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME,href])
        self.assertIs(calls[2][1]["allow_redirects"],False)
        self.assertEqual(session.child_frame.style_sheets,{})
        self.assertEqual(session.child_frame.style_loads[0]["error"],"ValueError")
        self.assertEqual(session._frame_bytes,len(source.encode())+256*1024)
        self.assertEqual(self.child_text(session.render()).get("color",""),"")

    def test_external_only_style_policy_opens_only_the_external_channel(self):
        policy = "frame-ancestors 'self'; style-src 'self'; script-src 'none'"
        href = "https://library.test:8080/child.css"
        child = Reply('<link rel="stylesheet" href="/child.css"><p>child</p>',
                      FRAME,"text/html","","","",True,(policy,))
        css = Reply("p{color:#123456}",href,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME,href])
        self.assertEqual(session.child_frame.status,"static")
        self.assertTrue(session.child_frame.external_styles)
        self.assertFalse(session.child_frame.element_styles)
        self.assertFalse(session.child_frame.attribute_styles)
        self.assertEqual(self.child_text(session.render()).get("color","").lower(),"#123456")

    def test_element_and_attribute_style_channels_do_not_open_each_other(self):
        element_policy = ("frame-ancestors 'self'; script-src 'none'; "
                          "style-src-elem 'unsafe-inline'; style-src-attr 'none'")
        element_child = Reply(
            '<style>p{color:#123456}</style><p style="color:#abcdef">child</p>',
            FRAME,"text/html","","","",True,(element_policy,))
        element,_ = self.open('<iframe src="/frame"></iframe>',element_child)
        self.assertTrue(element.child_frame.element_styles)
        self.assertFalse(element.child_frame.attribute_styles)
        self.assertEqual(self.child_text(element.render())["color"].lower(),"#123456")

        attribute_policy = ("frame-ancestors 'self'; script-src 'none'; "
                            "style-src-elem 'none'; style-src-attr 'unsafe-inline'")
        attribute_child = Reply(
            '<style>p{color:#123456}</style><p style="color:#abcdef">child</p>',
            FRAME,"text/html","","","",True,(attribute_policy,))
        attribute,_ = self.open('<iframe src="/frame"></iframe>',attribute_child)
        self.assertFalse(attribute.child_frame.element_styles)
        self.assertTrue(attribute.child_frame.attribute_styles)
        self.assertEqual(self.child_text(attribute.render())["color"].lower(),"#abcdef")

    def test_integrity_cross_origin_and_dynamic_links_never_gain_authority(self):
        allowed = "https://library.test:8080/allowed.css"
        source = """<link id="plain" rel="stylesheet" href="/allowed.css">
            <link rel="stylesheet" href="/pinned.css" integrity="sha256-AAAA">
            <link rel="stylesheet" href="https://elsewhere.test/cross.css">
            <p>child</p><script>
              document.getElementById('plain').setAttribute('href','/inserted.css');
              const added=document.createElement('link'); added.rel='stylesheet';
              added.href='/dynamic.css'; document.head.appendChild(added);
            </script>"""
        child = Reply(source,FRAME,"text/html","","","")
        css = Reply("p{color:#654321}",allowed,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{allowed:css})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertEqual(session.child_frame.style_loads,[])
        self.assertFalse(session.child_frame.paint_styles)
        # A scripted child receives no style authority, so neither the
        # original, rewritten nor dynamically inserted link can load or paint.
        self.assertEqual(self.child_text(session.render()).get("color",""),"")

    def test_same_href_link_cannot_borrow_an_admitted_stylesheet_body(self):
        href = "/shared.css"
        target = "https://library.test:8080/shared.css"
        tree = Document(FRAME)
        tree.feed('<link id="original" rel="stylesheet" href="/shared.css">'
                  '<link id="clone" rel="stylesheet" href="/shared.css">'
                  '<p>child</p>')
        tree.close()
        original = tree.dom[tree.ids["original"]][0]
        clone = tree.dom[tree.ids["clone"]][0]
        child = FrameContext(1,1,FRAME,FRAME,tree,
                             style_links={original:(href,target)},
                             style_sheets={target:"p{color:#123456}"})

        self.assertEqual(Session._frame_styles(child),{
            original:"p{color:#123456}"})
        entries = Session._frame_style_entries(child)
        self.assertEqual(entries.count(("url",original)),1)
        self.assertNotIn(("url",clone),entries)
        self.assertNotIn(("url",href),entries)

    def test_replacement_link_with_same_href_has_no_style_authority(self):
        href = "/shared.css"
        target = "https://library.test:8080/shared.css"
        initial = Document(FRAME)
        initial.feed('<link id="original" rel="stylesheet" href="/shared.css">')
        initial.close()
        original = initial.dom[initial.ids["original"]][0]

        live = Document(FRAME)
        live.feed('<link id="replacement" rel="stylesheet" href="/shared.css"><p>child</p>')
        live.close()
        replacement = live.dom[live.ids["replacement"]][0]
        # Model a genuine replacement ref. Snapshot validation independently
        # guarantees uniqueness; URL equality alone must never recover access.
        if replacement==original:
            live.dom[live.ids["replacement"]] = (
                original+100,*live.dom[live.ids["replacement"]][1:])
            replacement = original+100
        child = FrameContext(1,1,FRAME,FRAME,live,
                             style_links={original:(href,target)},
                             style_sheets={target:"p{color:#123456}"})

        self.assertEqual(Session._frame_styles(child),{})
        self.assertNotIn(("url",replacement),Session._frame_style_entries(child))

    def test_transient_meta_csp_cannot_hide_a_style_mutation_from_the_host(self):
        href = "https://library.test:8080/child.css"
        source = """<head><link rel="stylesheet" href="/child.css"></head>
            <p id="value" style="color:#abcdef">child</p><script>
              const policy=document.createElement('meta');
              policy.setAttribute('http-equiv','Content-Security-Policy');
              policy.setAttribute('content',"style-src 'none'");
              document.head.appendChild(policy);
              document.getElementById('value').style.setProperty('color','#ff0000');
              policy.remove();
            </script>"""
        child = Reply(source,FRAME,"text/html","","","")
        css = Reply("p{color:#123456}",href,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertEqual(session.child_frame.style_policy_image,())
        self.assertFalse(session.child_frame.paint_styles)
        self.assertEqual(session.child_frame.style_sheets,{})
        self.assertEqual(session.child_frame.style_links,{})
        self.assertNotIn(self.child_text(session.render()).get("color","").lower(),
                         ("#123456","#abcdef","#ff0000"))

    def test_revoked_child_styles_cannot_influence_script_geometry(self):
        source = """<style>#element{width:333px}</style>
            <div id="element"></div><div id="attribute" style="width:321px"></div>
            <p id="result">pending</p><script>
              document.getElementById('result').textContent=
                document.getElementById('element').getBoundingClientRect().width+'|'+
                document.getElementById('attribute').getBoundingClientRect().width;
            </script>"""
        child = Reply(source,FRAME,"text/html","","","")
        session,calls = self.open('<iframe src="/frame"></iframe>',child)

        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        text = "".join(session.child_frame.tree.titles)
        result = next(kids for _,tag,attrs,kids in session.child_frame.tree.dom
                      if tag=="p" and attrs.get("id")=="result")
        self.assertEqual(len(result),1,text)
        element_width,attribute_width = result[0].split("|")
        self.assertNotEqual(float(element_width),333)
        self.assertNotEqual(float(attribute_width),321)

    def test_removing_initial_meta_csp_never_restores_style_authority(self):
        href = "https://library.test:8080/child.css"
        policy = "script-src 'nonce-c2FmZQ=='; style-src 'self' 'unsafe-inline'"
        source = f"""<head><meta http-equiv="Content-Security-Policy" content="{policy}">
            <link rel="stylesheet" href="/child.css"></head>
            <p style="color:#abcdef">child</p><script nonce="c2FmZQ==">
              document.querySelector('meta').remove();
            </script>"""
        child = Reply(source,FRAME,"text/html","","","")
        css = Reply("p{color:#123456}",href,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertEqual(session.child_frame.status,"active")
        self.assertFalse(session.child_frame.paint_styles)
        self.assertNotIn(self.child_text(session.render()).get("color","").lower(),
                         ("#123456","#abcdef"))

    def test_later_child_snapshot_cannot_reenable_styles(self):
        href = "https://library.test:8080/child.css"
        child = Reply('<link rel="stylesheet" href="/child.css"><p>child</p><script>0</script>',
                      FRAME,"text/html","","","")
        css = Reply("p{color:#123456}",href,"text/css","","","")
        parent = '<iframe id="child" width="80" src="/frame"></iframe><script>0</script>'

        session,calls = self.open(parent,child,{href:css})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertFalse(session.child_frame.paint_styles)
        self.assertEqual(self.child_text(session.render()).get("color",""),"")
        session.child_frame.hidden_paint_key = b"stale"
        self.assertIs(session.child_frame.realm.command("""
            const policy=document.createElement('meta');
            policy.setAttribute('http-equiv','Content-Security-Policy');
            policy.setAttribute('content',"style-src 'none'");
            document.head.appendChild(policy);
        ""","s"),True)
        self.assertIs(session.realm.command(
            "document.getElementById('child').setAttribute('width','120')","s"),True)
        session.update()

        self.assertFalse(session.child_frame.paint_styles)
        self.assertIsNone(session.child_frame.hidden_paint_key)
        self.assertEqual(self.child_text(session.render()).get("color",""),"")

    def test_inactive_and_foreign_content_styles_never_request_or_apply(self):
        source = """<noscript><link rel="stylesheet" href="/noscript.css">
              <style>p{color:#111111}</style></noscript>
            <svg><link rel="stylesheet" href="/svg.css"><style>p{color:#222222}</style></svg>
            <math><link rel="stylesheet" href="/math.css"><style>p{color:#333333}</style></math>
            <object><link rel="stylesheet" href="/object.css"><style>p{color:#444444}</style></object>
            <iframe><link rel="stylesheet" href="/nested.css"></iframe>
            <template><link rel="stylesheet" href="/template.css"></template>
            <p>child</p>"""
        child = Reply(source,FRAME,"text/html","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child)
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertEqual(session.child_frame.style_loads,[])
        self.assertEqual(session.child_frame.style_sheets,{})
        self.assertEqual(self.child_text(session.render()).get("color",""),"")

    def test_inactive_bases_cannot_retarget_an_active_stylesheet(self):
        href = "https://library.test:8080/child.css"
        css = Reply("p{color:#123456}",href,"text/css","","","")
        for tag in ("noscript","svg","math","object","iframe","template"):
            with self.subTest(tag=tag):
                source = (f'<{tag}><base href="/inert/"></{tag}>'
                          '<link rel="stylesheet" href="/child.css"><p>child</p>')
                child = Reply(source,FRAME,"text/html","","","")

                session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css})
                self.assertEqual([url for url,_ in calls],[SITE,FRAME,href])
                self.assertEqual(session.child_frame.style_base,FRAME)
                self.assertEqual(self.child_text(session.render())["color"].lower(),"#123456")

    def test_inactive_inline_style_attributes_do_not_paint(self):
        source = """<noscript><p style="color:#123456">noscript child</p></noscript>
            <math><p style="color:#234567">math child</p></math>
            <p style="color:#345678">active child</p>"""
        child = Reply(source,FRAME,"text/html","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child)
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        surface, = session.render()["frames"].values()
        text = {row["data"]:row.get("color","").lower() for row in surface["runs"]
                if row["kind"]=="text"}
        self.assertEqual(text["noscript child"],"")
        self.assertEqual(text["math child"],"")
        self.assertEqual(text["active child"],"#345678")

    def test_inactive_meta_csp_and_base_do_not_restrict_active_styles(self):
        href = "https://library.test:8080/child.css"
        policy = "base-uri 'none'; style-src 'none'"
        source = f'''<noscript><base href="/inert/">
            <meta http-equiv="Content-Security-Policy" content="{policy}"></noscript>
            <link rel="stylesheet" href="/child.css"><p>child</p>'''
        child = Reply(source,FRAME,"text/html","","","")
        css = Reply("p{color:#123456}",href,"text/css","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child,{href:css})
        self.assertEqual([url for url,_ in calls],[SITE,FRAME,href])
        self.assertFalse(session.child_frame.style_policy_image)
        self.assertEqual(self.child_text(session.render())["color"].lower(),"#123456")

    def test_active_inline_style_still_paints_in_a_static_child(self):
        child = Reply('<style type=" TEXT/CSS " media="screen">p{color:#123456}</style><p>child</p>',
                      FRAME,"text/html","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child)
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertTrue(session.child_frame.paint_styles)
        self.assertEqual(self.child_text(session.render())["color"].lower(),"#123456")

    def test_non_css_link_and_style_types_are_inert(self):
        source = """<link rel="stylesheet" type="text/plain" href="/plain.css">
            <style type="text/plain">p{color:#123456}</style><p>child</p>"""
        child = Reply(source,FRAME,"text/html","","","")

        session,calls = self.open('<iframe src="/frame"></iframe>',child)
        self.assertEqual([url for url,_ in calls],[SITE,FRAME])
        self.assertEqual(session.child_frame.style_loads,[])
        self.assertEqual(self.child_text(session.render()).get("color",""),"")

    def test_failed_styles_spend_the_shared_bytes_but_do_not_cancel_frame_load(self):
        links = "".join(f'<link rel="stylesheet" href="/{index}.css">' for index in range(4))
        child = Reply(links+"<p>child</p>",FRAME,"text/html","","","")
        resources = {f"https://library.test:8080/{index}.css":ValueError("failed")
                     for index in range(4)}
        parent = """<iframe id="child" src="/frame"></iframe><script>
            globalThis.loads=0;
            document.getElementById('child').addEventListener('load',()=>loads++);
        </script>"""

        session,calls = self.open(parent,child,resources)
        self.assertEqual(len(calls),6)
        self.assertEqual(session._frame_request_count,5)
        self.assertEqual(session._frame_bytes,1024*1024)
        self.assertEqual(len(session.child_frame.style_loads),4)
        self.assertTrue(all(row["error"]=="ValueError"
                            for row in session.child_frame.style_loads))
        self.assertIs(session.realm.command(
            "if(loads!==1)throw new Error('load count')","s"),True)
        self.assertEqual(self.child_text(session.render()).get("color",""),"")

        self.assertIs(session.realm.command(
            "document.getElementById('child').src='/later'","s"),True)
        with patch("browser.fetch") as retry:
            session.update()
        retry.assert_not_called()
        self.assertEqual(session.frame_loads[-1]["error"],"TimeoutError")

    def test_unique_styles_share_the_sixteen_request_document_cap(self):
        links = '<link rel="stylesheet" href="/0.css">'
        links += "".join(f'<link rel="stylesheet" href="/{index}.css">'
                         for index in range(20))
        child = Reply(links+"<p>child</p>",FRAME,"text/html","","","")
        resources = {}
        for index in range(20):
            url = f"https://library.test:8080/{index}.css"
            resources[url] = Reply("",url,"text/css","","","",resource_bytes=1)

        session,calls = self.open('<iframe src="/frame"></iframe>',child,resources)
        style_urls = [url for url,_ in calls[2:]]
        self.assertEqual(style_urls,[f"https://library.test:8080/{index}.css"
                                     for index in range(15)])
        self.assertEqual(style_urls.count("https://library.test:8080/0.css"),1)
        self.assertEqual(session._frame_request_count,16)
        self.assertEqual(len(session.child_frame.style_loads),15)


if __name__ == "__main__":
    unittest.main()
