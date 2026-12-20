"""Only admit original stylesheet links for early and post-render geometry."""
from unittest.mock import patch
import unittest

from test_page import Document, ENGINE
from browser import Session
from styles import measurement_sheets, selector_names
from transport import Reply

SITE = "https://library.test/"
POLICY = "script-src 'nonce-Y29kZQ=='; style-src 'self' 'unsafe-inline'"
LINK = '<link rel="stylesheet" href="layout.css">'
MARKUP = """<html><head><title>Start</title>%s</head><body>
    <main><div class="tile" id="item">One</div></main>
    <input type="search"><button>Measure</button>
    <script nonce="Y29kZQ==">
        const box=document.getElementById("item");
        function measure(){document.title=String(box.offsetWidth)}
        document.querySelector("button").addEventListener("click",measure);
        document.querySelector("input").addEventListener("change",measure);
        window.addEventListener("resize",measure);
    </script></body></html>"""


class MeasurementSheets(unittest.TestCase):
    def open_page(self, sheets, links=LINK, policy=POLICY, custom=None, extra=""):
        html = (MARKUP%links).replace("</script>",extra+"</script>")
        reply = Reply(html,SITE,"text/html","","","",bool(policy),(policy,) if policy else ())
        network = patch("browser.fetch",return_value=reply)
        def loaded(refs,*args,**kwargs):
            observations = kwargs.get("observations")
            if observations is not None:
                for i,_ in enumerate(dict.fromkeys(url for url,_ in refs),1):
                    observations.append({"id":i})
            cors = set(kwargs.get("cors_keys",()))
            available = {(k if k.startswith("https://") else SITE+k):v for k,v in sheets.items()}
            return {url:value for url,value in available.items()
                    if url.startswith(SITE) or url in cors}
        assets = patch("browser.assets",side_effect=loaded)
        self.network = network.start()
        self.assets = assets.start()
        self.addCleanup(network.stop)
        self.addCleanup(assets.stop)
        s = Session(SITE,"strict",ENGINE,custom=custom)
        self.addCleanup(s.close)
        self.assertEqual(s.status,"active")
        return s

    def test_external_escaped_name_reaches_layout_without_becoming_a_selector_list(self):
        extra = r"""
        box.className='sm:w-1/2';
        document.addEventListener("DOMContentLoaded",measure);
        """
        css = r".sm\:w-1\/2{width:93px}.missing\,div{width:501px!important}"
        session = self.open_page({"layout.css":css},extra=extra)
        self.assertEqual(session.render()["title"],"93")
        self.assets.assert_called_once()

    def test_ready_names_never_supply_stylesheet_urls(self):
        extra = r"""
        box.id='changed:id';
        box.className='other https://outside.test/foreign.css';
        const link=document.createElement("link");
        link.setAttribute("rel","stylesheet");
        link.setAttribute("href","other.css");
        document.head.appendChild(link);
        document.addEventListener("DOMContentLoaded",measure);
        """
        s = self.open_page({"layout.css":r"#changed\:id{width:93px}"},extra=extra)
        # Before ready, only originally admitted links may be fetched.
        self.assets.assert_called_once()
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"layout.css",SITE+"layout.css")])
        self.assertEqual(s.render()["title"],"93")
        # The later, ordinary render sees the newly inserted same-origin
        # stylesheet. Neither pass may request the URL from className.
        self.assertEqual([c.args[0] for c in self.assets.call_args_list],
                         [[(SITE+path,SITE+path)] for path in ("layout.css","other.css")])

    def test_ready_names_are_bounded_and_do_not_displace_original_classes(self):
        extra = """
        const other=document.createElement('div');
        other.className=Array.from({length:600},(_,i)=>'item'+i).join(" ");
        document.body.appendChild(other);
        document.addEventListener("DOMContentLoaded",measure);
        """
        dynamic = "".join(".item%d{width:7px}" % i for i in range(512))
        s = self.open_page({"layout.css":dynamic+".tile{width:93px}"},extra=extra)
        self.assertEqual(s.render()["title"],"93")
        hints=s.realm.command({"op":"readyStyleLinks"})
        self.assertEqual(len(hints["names"]),512)
        self.assertNotIn(".item512",hints["names"])

    def test_indexed_classes_keep_exact_tokens_compounds_and_live_changes(self):
        css = r"""<style>div{width:20px}.tile{width:93px}.missing.tile{width:501px}
            .not-here .tile{width:502px}.sm\:title{width:45px}</style>"""
        extra = """
        const seen=[box.offsetWidth];
        for (const name of ["sm:title", "tiles", "tile missing", "tile"]) {
            box.className=name;
            seen.push(box.offsetWidth);
        }
        box.parentNode.className="not-here";
        seen.push(box.offsetWidth);
        document.title=seen.join(",");
        """
        s = self.open_page({},links=css,extra=extra)
        self.assertEqual(s.render()["title"],"93,45,20,501,93,502")

    def test_only_a_class_key_can_satisfy_an_indexed_class(self):
        extra = """
        try {
            const other=document.createElement(".tile");
            document.body.appendChild(other);
            document.title=String(other.offsetWidth);
            other.remove();
        } catch (e) {
            if (e.name==="InvalidCharacterError") document.title="rejected";
        }
        """
        s = self.open_page({},links="<style>*{width:20px}.tile{width:93px}</style>",extra=extra)
        self.assertEqual(s.render()["title"],"rejected")

    def test_ready_names_preserve_source_order_and_reserved_bytes(self):
        primary, changed = {".tile"}, {".added"}
        css = ".added{width:1px}.tile{width:2px}.added{width:3px}"
        self.assertEqual(measurement_sheets({"s":css},primary,800,changed),[["s",css]])
        # A long prefix of new selectors cannot evict a later sheet.
        first = (".added"*40+"{width:7px}")*300
        last = ".tile{width:93px}"*32
        sent = measurement_sheets({"a":first,"b":last},primary,800,changed)
        self.assertEqual(sent[-1],["b",last])
        self.assertLessEqual(sum(len(s) for _,s in sent),65536)

    def test_escaped_star_is_a_literal_class_in_geometry(self):
        extra = r"""
        box.className="tile *";
        const before=box.offsetWidth;
        box.classList.remove("*");
        document.title=before+"|"+box.offsetWidth;
        """
        css = r"<style>.tile{width:7px}.\2a{width:93px}</style>"
        s = self.open_page({},links=css,extra=extra)
        self.assertEqual(s.render()["title"],"93|7")

    def test_resize_observer_sees_the_permitted_sheet_on_first_delivery(self):
        extra = """
        new ResizeObserver(([row])=>document.title=String(row.contentRect.width)).observe(box);
        """
        s=self.open_page({"layout.css":".tile{width:218px}"},extra=extra)
        self.assertEqual(s.render()["title"],"218")
        self.assets.assert_called_once()

    def test_before_ready_and_first_render_share_one_allowed_request(self):
        extra = """
        const initial=box.offsetWidth;
        document.addEventListener("DOMContentLoaded",()=>document.title=initial+"/"+box.offsetWidth);
        window.addEventListener("load",()=>document.title+="/"+box.offsetWidth);
        """
        s = self.open_page({"layout.css":".tile{width:93px}"},
                           "<style>.tile{width:37px}</style>"+LINK,extra=extra)
        self.assets.assert_called_once()
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"layout.css",SITE+"layout.css")])
        self.assertEqual(self.assets.call_args.kwargs["expanded_keys"],frozenset({SITE+"layout.css"}))
        self.assertEqual(self.assets.call_args.kwargs["expanded_ceiling"],1024*1024)
        self.assertEqual(s.render()["title"],"37/93/93")
        self.network.assert_called_once()
        self.assets.assert_called_once()

    def test_cors_granted_cross_origin_sheet_reaches_first_geometry_only(self):
        external="https://static.library-cdn.test/layout.css"
        links=f'<link rel="stylesheet" href="{external}">'
        extra='''
        document.addEventListener("DOMContentLoaded",()=>{
            measure();
            document.title+="/"+typeof document.styleSheets;
        });
        '''
        s=self.open_page({external:".tile{width:93px}"},links,policy="",extra=extra)
        self.assertEqual(s.render()["title"],"93/undefined")
        self.assets.assert_called_once()
        call=self.assets.call_args
        self.assertEqual(call.args[0],[(external,external)])
        self.assertEqual(call.kwargs["cors_keys"],frozenset({external}))
        self.assertEqual(call.kwargs["expanded_keys"],frozenset({external}))

    def test_cross_origin_sheet_also_loads_on_ordinary_first_paint(self):
        external="https://static.library-cdn.test/layout.css"
        s=self.open_page({external:".tile{width:93px}"},
                         f'<link rel="stylesheet" href="{external}">',policy="")
        self.assets.assert_not_called()
        s.render()
        self.assets.assert_called_once()
        self.assertEqual(self.assets.call_args.kwargs["cors_keys"],frozenset({external}))

    def test_cross_origin_style_profile_is_parser_bound_and_duplicate_safe(self):
        markup='''
        <link rel="stylesheet" href="safe.css">
        <link rel="stylesheet" href="anonymous.css" crossorigin="anonymous">
        <link rel="stylesheet" href="typed.css" type=" text/CSS ">
        <link rel="stylesheet" href="integrity.css" integrity="sha256-x">
        <link rel="stylesheet" href="credentials.css" crossorigin="use-credentials">
        <link rel="stylesheet" href="disabled.css" disabled>
        <link rel="alternate stylesheet" href="alternate.css">
        <link rel="stylesheet" href="type.css" type="text/plain">
        <noscript><link rel="stylesheet" href="inert.css"></noscript>
        '''
        tree=Document(SITE)
        tree.feed(markup)
        tree.close()
        self.assertEqual(tree.cors_style_links,[
            ("safe.css",True),("anonymous.css",True),("typed.css",True),
            ("integrity.css",False),("credentials.css",False),("disabled.css",False),
            ("alternate.css",False),("type.css",False),
        ])

        external="https://static.library-cdn.test/shared.css"
        links=(f'<link rel="stylesheet" href="{external}">'+
               f'<link rel="stylesheet" href="{external}" integrity="sha256-x">')
        s=self.open_page({external:".tile{width:93px}"},links,policy="",
                         extra='document.addEventListener("DOMContentLoaded",measure);')
        self.assertNotEqual(s.render()["title"],"93")
        self.assertEqual(self.assets.call_args.kwargs["cors_keys"],frozenset())

    def test_startup_mutations_can_only_revoke_cross_origin_style_authority(self):
        external="https://static.library-cdn.test/layout.css"
        changes=(
            "link.setAttribute('integrity','sha256-x')",
            "link.setAttribute('crossorigin','use-credentials')",
            "link.setAttribute('disabled','')",
            "link.setAttribute('rel','alternate stylesheet')",
            "link.setAttribute('type','text/plain')",
        )
        for change in changes:
            with self.subTest(change=change):
                extra=f'''const link=document.querySelector("link"); {change};
                    document.addEventListener("DOMContentLoaded",measure);'''
                self.open_page({external:".tile{{width:93px}}"},
                               f'<link rel="stylesheet" href="{external}">',policy="",extra=extra)
                if self.assets.call_args is not None:
                    self.assertEqual(self.assets.call_args.kwargs["cors_keys"],frozenset())

    def test_live_dom_cannot_create_authority_missing_from_parser_link(self):
        external="https://static.library-cdn.test/layout.css"
        links=f'<link rel="stylesheet" href="{external}" integrity="sha256-x">'
        extra='document.querySelector("link").removeAttribute("integrity");'
        s=self.open_page({external:".tile{width:93px}"},links,policy="",extra=extra)
        self.assets.assert_not_called()
        s.render()
        self.assets.assert_called_once()
        self.assertEqual(self.assets.call_args.kwargs["cors_keys"],frozenset())

    def test_ready_style_capability_uses_primordials_and_checks_late_duplicates(self):
        urls=[f"https://static.library-cdn.test/{i}.css" for i in range(64)]
        links="".join(f'<link rel="stylesheet" href="{url}">' for url in urls)
        links+=f'<link rel="stylesheet" href="{urls[0]}">'
        extra='''
        const links=document.querySelectorAll("link"), target=links[64];
        target.setAttribute("crossorigin","use-credentials");
        const trim=String.prototype.trim, lower=String.prototype.toLowerCase;
        String.prototype.trim=function(){
          return String(this)==="use-credentials" ? "anonymous" : Reflect.apply(trim,this,[]);
        };
        String.prototype.toLowerCase=function(){
          return String(this)==="use-credentials" ? "anonymous" : Reflect.apply(lower,this,[]);
        };
        document.addEventListener("DOMContentLoaded",()=>{});
        '''
        self.open_page({url:"" for url in urls},links,policy="",extra=extra)
        allowed=self.assets.call_args.kwargs["cors_keys"]
        self.assertEqual(len(allowed),63)
        self.assertNotIn(urls[0],allowed)

    def test_invalid_cross_origin_style_origin_does_not_stop_the_page(self):
        valid="https://static.library-cdn.test/layout.css"
        invalid="https://static.library-cdn.test:bad/broken.css"
        links=(f'<link rel="stylesheet" href="{invalid}">'+
               f'<link rel="stylesheet" href="{valid}">')
        s=self.open_page({valid:".tile{width:93px}"},links,policy="",
                         extra='document.addEventListener("DOMContentLoaded",measure);')
        self.assertEqual(s.render()["title"],"93")
        self.assertEqual(self.assets.call_args.kwargs["cors_keys"],frozenset({valid}))

    def test_exact_host_style_source_admits_the_matching_sheet(self):
        policy="script-src 'nonce-Y29kZQ=='; style-src library.test 'unsafe-inline'"
        s = self.open_page({"layout.css":".tile{width:93px}"},policy=policy,
                           extra='document.addEventListener("DOMContentLoaded",measure);')
        self.assertEqual(s.render()["title"],"93")
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"layout.css",SITE+"layout.css")])

    def test_component_sheet_after_the_tenth_link_reaches_first_layout(self):
        names = [f"part-{i}.css" for i in range(23)] + ["layout.css"]
        links = "".join(f'<link rel="stylesheet" href="{name}">' for name in names)
        sheets = {name:(".tile{width:93px}" if name=="layout.css" else "") for name in names}
        s = self.open_page(sheets,links,extra='document.addEventListener("DOMContentLoaded",measure);')
        self.assertEqual(s.render()["title"],"93")
        self.assertEqual(len(self.assets.call_args.args[0]),24)
        self.assertEqual(self.assets.call_args.args[0][-1],(SITE+"layout.css",SITE+"layout.css"))

    def test_failed_early_request_does_not_repeat_on_first_render(self):
        extra = """
        document.addEventListener("DOMContentLoaded",()=>{
            measure();
            document.querySelector("link").setAttribute("href","./layout.css");
        });
        """
        s = self.open_page({},"<style>.tile{width:37px}</style>"+LINK,extra=extra)
        self.assets.assert_called_once()
        self.assertEqual(s.render()["title"],"37")
        self.assets.assert_called_once()

    def test_style_resource_counts_stop_at_the_first_missing_sheet_without_changing_paint(self):
        extra = """
        document.querySelector('link[href="removed.css"]').remove();
        document.addEventListener("DOMContentLoaded",measure);
        """
        links = (LINK+'<link rel="stylesheet" href="missing.css">'
                 '<link rel="stylesheet" href="removed.css">')
        s = self.open_page({"layout.css":".tile{width:93px}"},links,extra=extra)
        page = s.render()
        self.assertEqual(page["title"],"93")
        self.assertEqual(page["styleResources"],{
            "initial":3,"ready":2,"admitted":2,"loaded":1,"failed":1,
        })
        self.assertEqual(s.style_resources,page["styleResources"])
        self.assertEqual(self.assets.call_args.args[0],[
            (SITE+"layout.css",SITE+"layout.css"),
            (SITE+"missing.css",SITE+"missing.css"),
        ])
        self.assets.assert_called_once()
        from real_sites import record_fetches
        report = {}
        record_fetches(report,s)
        self.assertEqual(report["style_resources"],page["styleResources"])
        self.assertEqual(set(report["style_resources"]),
                         {"initial","ready","admitted","loaded","failed"})
        self.assertNotIn(".css",repr(report))

    def test_ready_filters_links_before_requesting_a_sheet(self):
        extra = """
        const links=document.querySelectorAll("link");
        links[0].remove();
        links[1].setAttribute("href","other.css");
        document.addEventListener("DOMContentLoaded",measure);
        """
        links = (LINK+'<link rel="stylesheet" href="old.css">'+
                 '<link rel="stylesheet" href="https://elsewhere.test/other.css">'+
                 '<link rel="stylesheet" href="keep.css">')
        s = self.open_page({"keep.css":".tile{width:78px}"},links,extra=extra)
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"keep.css",SITE+"keep.css")])
        self.assertEqual(s.tree.titles,["78"])

    def test_csp_or_changed_base_defers_or_denies_early_styles(self):
        extra = 'document.addEventListener("DOMContentLoaded",measure);'
        s = self.open_page({},LINK,POLICY+"; style-src-elem 'unsafe-inline'",extra=extra)
        self.assertEqual(s.render()["scriptErrors"],0)
        self.assets.assert_not_called()
        change = """
        const base=document.createElement("base");
        base.setAttribute("href","/different/");
        document.head.appendChild(base);
        """
        t = self.open_page({},LINK,extra=change+extra)
        self.assets.assert_not_called()
        t.render()
        self.assertEqual(self.assets.call_args.args[0],
                         [(SITE+"different/layout.css",SITE+"different/layout.css")])

    def test_replaced_history_defers_relative_links_to_the_new_base(self):
        extra = """
        history.replaceState({},"","/next/page");
        document.addEventListener("DOMContentLoaded",measure);
        """
        s = self.open_page({},LINK,extra=extra)
        self.assets.assert_not_called()
        s.render()
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"next/layout.css",SITE+"next/layout.css")])

    def test_allowed_styles_follow_link_order_and_update_before_resize(self):
        sheets = {"layout.css":".tile{width:93px} @media(min-width:900px){.tile{width:211px}}"}
        links = "<style>.tile{width:37px}</style>"+LINK
        s = self.open_page(sheets,links)
        self.assets.assert_not_called()
        with patch("browser.measurement_sheets",wraps=measurement_sheets) as project:
            page = s.render()
            project.assert_not_called()
            button = next(r["target"] for r in page["runs"] if r["data"]=="Measure")
            self.assertEqual(s.click(button)["title"],"211")
            self.assertEqual(s.resize(600)["title"],"93")
        self.network.assert_called_once()
        self.assets.assert_called_once()
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"layout.css",SITE+"layout.css")])

    def test_later_style_and_inline_mutation_win_without_resending_sheet(self):
        links = LINK+"<style>.tile{width:53px}</style>"
        s = self.open_page({"layout.css":".tile{width:24px}"},links,None)
        s.render()
        with patch.object(s.realm,"command",wraps=s.realm.command) as send, \
                patch("browser.measurement_sheets",wraps=measurement_sheets) as project:
            self.assertTrue(s.evaluate("measure()"))
            s.update()
            self.assertEqual(s.render()["title"],"53")
            self.assertTrue(s.evaluate("box.style.width='81px';measure()"))
            s.update()
            self.assertEqual(s.render()["title"],"81")
            project.assert_called_once()
            messages = [c.args[0] for c in send.call_args_list if isinstance(c.args[0],dict)
                        and c.args[0]["op"]=="layoutStyles"]
            self.assertEqual(messages,[dict(op="layoutStyles",sheets=[["layout.css",".tile{width:24px}"]])])
        self.assets.assert_called_once()

    def test_only_external_geometry_and_no_custom_rules_reach_the_realm(self):
        custom = {"site":SITE.rstrip("/"),"css":"#item{width:333px!important}"}
        s = self.open_page({"layout.css":".tile{width:72px}"},LINK,None,custom)
        page = s.render()
        target = next(r["target"] for r in page["runs"] if r["kind"]=="input")
        self.assertEqual(s.commit_search(target,"books")["title"],"72")
        self.assertTrue(s.evaluate('document.querySelector("link").remove()'))
        s.update()
        s.render()
        with patch.object(s.realm,"command",wraps=s.realm.command) as send:
            self.assertTrue(s.evaluate("measure()"))
            send.assert_any_call({"op":"layoutStyles","sheets":[]})
        self.assets.assert_called_once()

    def test_policy_denied_sheet_never_contributes_even_if_cached(self):
        links = "<style>.tile{width:37px}</style>"+LINK
        s = self.open_page({},links,POLICY+"; style-src-elem 'unsafe-inline'")
        s.sheets[SITE+"layout.css"] = ".tile{width:333px}"
        page = s.render()
        target = next(r["target"] for r in page["runs"] if r["kind"]=="input")
        self.assertEqual(s.commit_search(target,"books")["title"],"37")
        self.assets.assert_not_called()

    def test_responsive_container_uses_numeric_root_and_fallback_for_insets(self):
        # The container is capped at 800 CSS pixels, with symmetric insets.
        # The second stylesheet declares the step after its first use.
        css = """
            * { box-sizing:border-box }
            body { margin:0 }
            main { width:100%; margin:0 auto; max-width:calc(var(--Step, 4px)*100);
                   padding:0 calc(var(--missing, 6px)*2) }
            @media screen and (min-width:40em) {
                main { padding:0 calc(var(--Step) * 2 + 4px) }
            }
        """
        sizes = ":root{--Step:var(--unit);--unit:8px;--step:10px}"
        s = self.open_page({"layout.css":css,"sizes.css":sizes},
                           LINK+'<link rel="stylesheet" href="sizes.css">',
                           extra='document.addEventListener("DOMContentLoaded",measure);')
        self.assertEqual(s.render()["title"],"760")
        self.assertEqual(s.resize(390)["title"],"366")
        self.assertEqual(s.resize(720)["title"],"680")
        self.assets.assert_called_once()

    def test_root_values_remain_private_and_invalid_lengths_are_dropped(self):
        css = """
            :root { --url:url("/private"); --title:'secret'; --color:#ddee00;
                    --cycle:var(--cycle); --ok:4px; --reverse:row-reverse }
            main { padding:var(--title); width:var(--url); height:var(--color);
                   flex-direction:var(--reverse);
                   margin:0 calc(var(--url) * 3); column-gap:calc(10px - 2px;
                   }
            main { margin:0 calc(10px - 2px) var(--color);
                   width:var(--cycle, 18px); gap:var(--ok) calc(var(--ok) * 2);
                   flex-direction:row-reverse }
            @media (min-width:800px) { :root { --ok:6px } }
            .tile { flex-direction:column-reverse }
        """
        self.assertEqual(measurement_sheets({"a":css},{"main",".tile"},900),
                         [["a","main{width:18px;gap:6px calc(6px * 2);flex-direction:row-reverse}"
                               ".tile{flex-direction:column-reverse}"]])

    def test_projection_only_transfers_layout_values_and_known_selectors(self):
        doc = Document(SITE)
        doc.feed(MARKUP%LINK)
        doc.close()
        css = """
            .absent {height:999px}
            @keyframes slide { from {width:13px} }
            main > div.tile, .absent { color:#bada55; border: 2px solid red;
                background:url(/secret); --private:55px; padding: 2px 3px; width: 52px !important; }
            .tile { display:url(/secret);height:var(--private);font-size:"private"; }
            main:is(.a,.tile,.z) {width:23px}
            #item {width:calc(100% - 24px); height:4rem}
        """
        self.assertEqual(measurement_sheets({"layout.css":css},selector_names(doc.nodes),800),[["layout.css",
            "main > div.tile{border:2px solid;padding:2px 3px;width:52px!important}"
            "#item{width:calc(100% - 24px);height:4rem}"]])
        rules = measurement_sheets({"layout.css":".tile{width:1px}"*2600},selector_names(doc.nodes),800)
        self.assertEqual(rules[0][1].count("{"),512)
