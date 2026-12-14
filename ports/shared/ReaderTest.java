package io.tensetti.hive;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.List;

public class ReaderTest {
    private static void lockedQueries(String[] prefixes) throws Exception {
        String source=Files.readString(Path.of("tests/search-queries.sv.json")).replace("\r\n","\n");
        String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(source.getBytes(StandardCharsets.UTF_8)));
        if(!hash.equals("e22b78c74c5ff2b02d4117d55819d8529a42378f352ed1ed2b0e8d91392a02f0"))
            throw new AssertionError("Changed search fixture");
        // The checksum pins the format to one unescaped query per line.
        List<String> queries=source.substring(source.indexOf('[')+1,source.lastIndexOf(']')).lines()
            .map(String::trim).filter(line->!line.isEmpty()).map(line->line.substring(1,line.lastIndexOf('"'))).toList();
        if(queries.size()!=20 || Reader.SearchEngine.values().length!=prefixes.length) throw new AssertionError();
        int failures=0;
        for(Reader.SearchEngine engine:Reader.SearchEngine.values()){
            Reader.Tab tab=new Reader.Tab();
            int passed=0;
            for(String query:queries){
                String encoded=URLEncoder.encode(query,StandardCharsets.UTF_8).replace("+","%20").replace("*","%2A").replace("%7E","~");
                try{
                    tab.submit(query,engine);
                    if(tab.current().equals(prefixes[engine.ordinal()]+encoded) && tab.query().equals(query)){
                        passed++;
                        continue;
                    }
                } catch(IllegalArgumentException rejected){}
                System.err.println(engine+" failed: "+query);
                failures++;
            }
            System.out.println(engine+" "+passed+"/"+queries.size()+" offline search submissions");
        }
        if(failures!=0) throw new AssertionError(failures+" search submission failures");
    }

    private static void continuation() {
        String start="https://search.test/link/out", target="https://library.test/books/?first=1&last=2";
        String refresh="<meta http-equiv='Refresh' content='0; URL=https://library.test/books/?first=1&amp;last=2'>";
        String markup="<title>Vidare till sidan</title><body><script>location.replace('https://ignored.test/')</script>"
            +"<noscript>"+refresh+"</noscript></body>";
        Reader.Page page=Reader.parse(markup,start,List.of("default-src 'none'; script-src 'none', DEFAULT-SRC 'self'",
            "base-uri 'none'; form-action 'none'; block-all-mixed-content;"));
        assert page.url.equals(start) && page.title.equals("Vidare till sidan") && page.rows.size()==1;
        Reader.Row row=page.rows.get(0);
        assert row.continuation && !row.heading && row.link.equals(target) && row.text.equals("Fortsätt till library.test");
        assert Reader.parse(refresh,start).rows.get(0).link.equals(target);
        String quoted="<meta http-equiv=refresh content=\"00.0 ; uRl = 'https://other.test:8443/path'\">";
        assert Reader.parse(quoted,start).rows.get(0).text.equals("Fortsätt till other.test:8443");

        for(String invalid:new String[]{""," ",";;","sandbox","navigate-to *","default-src *, sandbox",
                "script-src 'none'; SCRIPT-src 'self'","report-to a,",",img-src *","script-src *\n",
                "default-src å","script-src *; unknown-directive *"}){
            assert Reader.parse(refresh,start,List.of("default-src *",invalid)).rows.isEmpty():invalid;
        }
        for(String content:new String[]{"1;URL=https://other.test/","0.01; URL=https://other.test/","0",
                "0;URL=//other.test/","0;URL=/relative","0;URL=http://other.test/","0;URL=javascript:alert(1)",
                "0;URL=https://user:pass@other.test/","0;URL=https://other.test:0/","0;URL=https://other.test:65536/",
                "0;URL=https://bad host/","0;URL=https://oth%65r.test/","0;URL=https://other.test/\\a",
                "0;URL="+start+"#part","0;URL=https://SEARCH.test:443/link/out","0;URL=https://search.test/link/../link/out",
                "0;URL=https://other.test/;URL=https://a.test/","0;URL=https://other.test/%ZZ",
                "0;URL=&quot;https://other.test/","0;URL=https://other.test/"+"x".repeat(4096)}){
            assert Reader.parse("<meta http-equiv=refresh content='"+content+"'>",start).rows.isEmpty():content;
        }
        for(String extra:new String[]{refresh,"<form></form>","<input>","<img src='a'>","<iframe></iframe>",
                "<template></template>","<svg></svg>","<button></button>","<style>body{}</style>",
                "<div class='captcha'></div>","<script src='/app.js'></script>","<meta http-equiv='unknown'>",
                "<meta http-equiv='content-security-policy' content=\"default-src 'none'\">",
                "<title>Verifiera att du är människa</title>","<title>Security check</title>"}){
            assert Reader.parse(refresh+extra,start).rows.stream().noneMatch(r->r.continuation):extra;
        }
        for(String duplicate:new String[]{"content='0;URL=https://other.test/'","http-equiv='other'"}){
            assert Reader.parse(refresh.substring(0,refresh.length()-1)+" "+duplicate+">",start).rows.isEmpty();
        }
        assert Reader.parse("<template>"+refresh+"</template>",start).rows.isEmpty();
        assert Reader.parse("<script>location.replace('https://library.test/')</script>",start).rows.isEmpty();
        Reader.Page content=Reader.parse(refresh+"<p>Verify</p><a href='/next'>Continue</a>",start);
        assert content.rows.size()==2 && content.rows.get(0).text.equals("Verify") && !content.rows.get(1).continuation;

        Reader.Tab tab=new Reader.Tab();
        tab.submit("bibliotek",Reader.SearchEngine.Mojeek);
        tab.follow(start,false);
        tab.visit("https://old.test/");
        tab.position--;
        tab.follow(row.link,row.continuation);
        assert tab.history.size()==2 && tab.position==1 && tab.current().equals(target) && tab.query().isEmpty();
        tab.position--;
        assert tab.query().equals("bibliotek");
        tab.follow(target,true);
        assert tab.history.size()==1 && tab.current().equals(target) && tab.query().isEmpty();
        Reader.Tab empty=new Reader.Tab();
        empty.follow(target,true);
        assert empty.position==0 && empty.history.size()==1 && empty.current().equals(target);
        System.out.println("PASS explicit continuation, policy and back/forward");
    }

    private static void siteSearch() throws Exception {
        String root="https://town.test/library/index?q=old#links";
        String field="<input type=search name=term value=private>";
        String form="<form method=GET action='search'>"+field+"<button>Sök</button></form>";
        String article="<a href='/article'>Artikel</a>";
        Reader.Page page=Reader.parse(form+article,root,List.of("default-src 'none'", "FORM-ACTION 'SELF' https://other.test/"));
        assert page.rows.size()==1 && page.rows.get(0).link.equals("https://town.test/article");
        assert page.siteSearch!=null && page.siteSearch.label.equals("Sök på town.test");
        String phrase="röda hus & C++ #1?= ~*";
        String destination="https://town.test/library/search?term=r%C3%B6da+hus+%26+C%2B%2B+%231%3F%3D+%7E*";
        assert page.siteSearch.destination(phrase).equals(destination);
        assert Reader.parse("<form role=search><input name=q></form>",root).siteSearch.destination("å")
            .equals("https://town.test/library/index?q=%C3%A5");
        String absolute="<form action='https://books.test:443'>"+field+"<input type=submit></form>";
        assert Reader.parse(absolute,"https://books.test/").siteSearch.destination("Ö").equals("https://books.test:443/?term=%C3%96");
        assert Reader.parse("<a href=a href=b>Artikel</a>"+form+form,root).siteSearch!=null;

        for(String policy:new String[]{"form-action 'none'","form-action *","sandbox allow-forms","navigate-to *",
            "form-action 'self', form-action 'none'","form-action 'self'; form-action 'self'","form-action 'self' 'none'"})
            assert Reader.parse(form,root,List.of("form-action 'self'",policy)).siteSearch==null:policy;
        for(String action:new String[]{"http://town.test/","//town.test/","https://town.test:444/","https://other.test/",
            "https://user@town.test/","https://town.test@other.test/","javascript:bad","/search?token=x","/x#fragment","/bad\\path"})
            assert Reader.parse("<form action='"+action+"'>"+field+"</form>",root).siteSearch==null:action;
        for(String invalid:new String[]{"<form method=post>"+field+"</form>","<form>"+field+field+"</form>",
            "<form action='/safe' action='/bad'>"+field+"</form>","<form><input type=search name=q name=token></form>",
            "<form role=search><input type=password name=q></form>","<form><input type=text name=q></form>",
            "<form><input type=search name='q&amp;other'></form>","<form>"+field+"<input type=hidden name=token></form>",
            "<form>"+field+"<button formaction='/other'>Sök</button></form>","<form>"+field+"<button name=add>Sök</button></form>",
            "<form>"+field+"<textarea></textarea></form>","<form onsubmit='check()'>"+field+"</form>",
            "<form>"+field.replace("name=","readonly name=")+"</form>","<form>"+field.replace("name=","pattern='\\d+' name=")+"</form>",
            "<form>"+field.replace("name=","form='elsewhere' name=")+"</form>","<form id=x>"+field+"</form><input form=x>",
            "<form>"+field,"<form target=_blank>"+field+"</form>",form+form.replace("term","another"),
            "<fieldset disabled>"+form+"</fieldset>","<section inert>"+form+"</section>","<div hidden>"+form+"</div>",
            "<div aria-hidden=true>"+form+"</div>","<div style='display:none'>"+form+"</div>","<template>"+form+"</template>",
            "<base href='/other/'>"+form,"<base target=_blank>"+form,"<title>CAPTCHA</title>"+form,
            "<meta http-equiv=content-security-policy content=\"form-action 'none'\">"+form})
            assert Reader.parse(invalid,root).siteSearch==null:invalid;
        Reader.Page post=Reader.parse("<form method=post>"+field+article+"</form>",root);
        assert post.siteSearch==null && post.rows.size()==1 && post.rows.get(0).link.equals("https://town.test/article");

        Reader.Tab tab=new Reader.Tab();
        tab.visit(root);
        tab.loaded(page);
        for(String invalid:new String[]{"","  ","a\nb","å".repeat(900)}){
            try{tab.searchSite(page.siteSearch,invalid);throw new AssertionError();}
            catch(IllegalArgumentException expected){}
        }
        assert tab.history.size()==1 && tab.current().equals(root);
        tab.searchSite(page.siteSearch,phrase);
        assert tab.current().equals(destination) && tab.query().isEmpty() && tab.request()==Reader.Request.SITE;
        assert Reader.redirect(destination,"/hits",tab.request()).equals("https://town.test/hits");
        for(String blocked:new String[]{"https://town.test:8443/","//other.test/hits"}){
            try{Reader.redirect(destination,blocked,tab.request());throw new AssertionError(blocked);}
            catch(Reader.AccessRefused expected){}
        }
        assert Reader.redirect(destination,"//other.test/hits",Reader.Request.PAGE).equals("https://other.test/hits");
        try{tab.searchSite(page.siteSearch,"stale");throw new AssertionError();}catch(IllegalArgumentException expected){}
        Reader.Page verification=Reader.checkedPage(Reader.parse("<title>CAPTCHA</title>"+form,"https://town.test/?token=private"),202,true);
        tab.loaded(verification);
        assert verification.siteSearch==null && tab.current().equals(destination) && !tab.refusal().contains("Byt sökmotor");
        tab.position--;
        assert tab.current().equals(root) && tab.request()==Reader.Request.PAGE;
        tab.position++;
        assert tab.refusal()!=null && tab.request()==Reader.Request.SITE;
        System.out.println("PASS explicit site search, same-origin redirects, CSP, hidden controls and history");
    }

    private static void popovers() throws Exception {
        String url="https://library.test/books/";
        String form="<form><input type=search name=q></form>";
        String menu="<button popovertarget=languages>Språk</button><div id=languages popover=auto>"
            +"<h2>Välj språk</h2><a href='../en'>English</a>"+form+"</div>";
        Reader.Page page=Reader.parse(menu+"<main>Nyheter</main>",url);
        assert page.rows.size()==1 && page.rows.get(0).text.equals("Nyheter") && page.siteSearch==null;
        assert page.panels.size()==2 && page.panels.get(0).heading && page.panels.get(0).text.equals("Välj språk");
        assert page.panels.get(1).link.equals("https://library.test/en") && !page.panels.get(1).continuation;
        assert Reader.parse(menu+form,url).siteSearch!=null;
        for(String blocked:new String[]{"<form popover><input type=search name=q></form>",
                "<form><input popover type=search name=q></form>",
                "<form><span popover><input type=search name=q></span></form>",
                "<form><input type=search name=q><button popovertarget=other>Visa</button></form>"})
            assert Reader.parse(blocked,url).siteSearch==null:blocked;

        Reader.Page inline=Reader.parse("<h1><a href='/article'>Läs<span POPOVER=manual>Hjälp</span> mer</a></h1>"
            +"<span popover>A<span popover>Inuti</span>B</span>",url);
        assert inline.rows.size()==1 && inline.rows.get(0).heading && inline.rows.get(0).text.equals("Läs mer");
        assert inline.rows.get(0).link.equals("https://library.test/article");
        assert inline.panels.stream().map(r->r.text).toList().equals(List.of("Hjälp","A","Inuti","B"));
        assert inline.panels.stream().allMatch(r->!r.heading && r.link.isEmpty());

        String restricted="<div popover><a href='javascript:alert(1)'>Text</a><script>hidden</script>"
            +"<a href='http://other.test/'>Osäker</a><input value=secret><button>hidden</button>"
            +"<span hidden>hidden</span><aside style='display: none'>hidden</aside></div>";
        Reader.Page inert=Reader.parse(restricted,url);
        assert inert.rows.isEmpty() && inert.panels.size()==2;
        assert inert.panels.stream().allMatch(r->r.link.isEmpty() && !r.text.contains("hidden"));
        for(String attr:new String[]{"hidden","inert","aria-hidden=true","style='visibility:hidden'"}) {
            Reader.Page suppressed=Reader.parse("<div "+attr+">"+menu+"</div>",url);
            assert suppressed.rows.isEmpty() && suppressed.panels.isEmpty() && suppressed.siteSearch==null:attr;
        }
        assert Reader.parse("<template>"+menu+"</template>",url).panels.isEmpty();
        assert Reader.parse("<div popover><main>Artikel</main>",url).rows.get(0).text.equals("Artikel");
        Reader.Page base=Reader.parse("<base href='https://other.test/'><div popover><a href='help'>Help</a></div>",
            url,List.of("base-uri 'none'"));
        assert base.panels.get(0).link.equals(url+"help");
        String refresh="<meta http-equiv=refresh content='0;URL=https://example.test/'>";
        assert Reader.parse(refresh+"<span popover>Välj</span>",url).rows.isEmpty();
        assert Reader.parse("<div popover>"+refresh+"</div>",url).rows.isEmpty();

        String many="<div popover>"+"<p>Val</p>".repeat(501)+"</div>";
        Reader.Page longPage=Reader.parse(many+"<p>Artikel</p>".repeat(499),url);
        assert longPage.rows.size()==499 && longPage.panels.size()==1;
        assert longPage.rows.stream().allMatch(r->r.text.equals("Artikel"));
        for(int status:new int[]{200,202}) {
            String title=status==200?"<title>Search CAPTCHA</title>":"<title>Search</title>";
            Reader.Page challenge=Reader.checkedPage(Reader.parse(title+form+
                "<div popover>Verify you are human</div>"+many+"<p>Artikel</p>".repeat(500),url),status,true);
            assert challenge.verification && challenge.panels.isEmpty() && challenge.siteSearch==null;
            assert challenge.rows.size()==500;
        }
        Reader.Page article=Reader.checkedPage(Reader.parse("<title>Search results</title><p>Article</p>"+
            "<div popover>How to verify you are human</div>"+form,url),200,true);
        assert !article.verification && article.panels.size()==1 && article.rows.size()==1;
        assert article.siteSearch==null;
        Reader.Page gate=Reader.checkedPage(Reader.parse("<title>CAPTCHA</title>"+menu,url),200,true);
        assert gate.verification && gate.panels.isEmpty();
        Reader.Page direct=Reader.checkedPage(Reader.parse("<title>CAPTCHA</title>"+menu,url),200,false);
        assert !direct.verification && direct.panels.isEmpty();
        Reader.Page scoped=Reader.parse("<div popover><base href='https://other.test/'></div>"+
            "<a href='help'>Hjälp</a>",url);
        assert scoped.rows.get(0).link.equals(url+"help");
        System.out.println("PASS closed popovers, independent links, row budget and verification");
    }

    private static void refusals() throws Exception {
        Reader.checkStatus(200);
        Reader.Tab tab=new Reader.Tab();
        String query="bibliotek i Trelleborg";
        for(int status:new int[]{403,429,404}){
            tab.submit(query,Reader.SearchEngine.Mojeek);
            String original=tab.current();
            assert tab.refusal()==null;
            try {
                Reader.checkStatus(status);
                throw new AssertionError("Unexpected success for "+status);
            } catch(Reader.AccessRefused refused) {
                assert status==403 || status==429;
                tab.refuse(refused);
                String message=tab.refusal();
                assert message.contains(status==403?"nekade åtkomst":"Försök igen senare");
                assert message.contains("Byt sökmotor") && !message.contains(query);
                assert tab.current().equals(original) && tab.query().equals(query);
                tab.visit("https://example.test/other");
                assert tab.refusal()==null;
                tab.refuse(refused);
                assert !tab.refusal().contains("Byt sökmotor");
                tab.position--;
                assert tab.refusal().equals(message) && tab.query().equals(query);
                tab.retry();
                assert tab.refusal()==null && tab.query().equals(query);
                tab.refuse(refused);
                tab.submit(query,Reader.SearchEngine.Mojeek);
                assert tab.refusal()==null && tab.current().equals(original);
            } catch(java.io.IOException other) {
                assert status==404;
            }
        }
        System.out.println("PASS HTTP 403/429 guidance, saved search and explicit retry");
    }

    private static void verification() throws Exception {
        String query="bibliotek i Trelleborg", challenge="https://verify.test/path?token=private";
        for(int status:new int[]{200,202}) {
            Reader.Tab tab=new Reader.Tab();
            tab.submit(query,Reader.SearchEngine.Mojeek);
            String original=tab.current();
            String html=(status==200?"<title>Search CAPTCHA</title>":"<title>Search</title>")+
                "<p>Verify <strong>you are</strong> human</p><form><input value=private></form>";
            Reader.Page page=Reader.checkedPage(Reader.parse(html,challenge),status,true);
            String displayed=tab.loaded(page);
            assert displayed.equals(challenge) && tab.current().equals(original);
            assert !tab.history.contains(challenge);
            assert page.rows.size()==1 && page.rows.get(0).text.equals("Verify you are human");
            String message=tab.refusal();
            assert message!=null && message.contains("verifiering") && message.contains("Byt sökmotor");
            assert !message.contains("private") && !message.contains(query) && !message.contains("Verify");
            tab.visit("https://help.test/");
            assert tab.refusal()==null;
            tab.position--;
            assert tab.refusal().equals(message) && tab.query().equals(query) && tab.current().equals(original);
            tab.retry();
            assert tab.refusal()==null && tab.current().equals(original);
        }
        for(String title:new String[]{" CAPTCHA ","Verifiera att du är en människa","Verify&nbsp;you are human"}){
            String html="<title>"+title+"</title>";
            assert Reader.checkedPage(Reader.parse(html,challenge),200,true).verification;
            assert !Reader.checkedPage(Reader.parse(html,challenge),200,false).verification;
        }
        for(String html:new String[]{"<title>How CAPTCHA works</title><p>What is CAPTCHA?</p>",
            "<title>CAPTCHA search</title><a href='/result'>Verify you are human</a>",
            "<title>CAPTCHA search</title><p>Verify you</p><p>are human</p>",
            "<title>Search results</title><p>Verify you are human</p>"}) {
            assert !Reader.checkedPage(Reader.parse(html,challenge),200,true).verification;
        }
        try {
            Reader.checkedPage(Reader.parse("<title>Processing</title>",challenge),202,true);
            throw new AssertionError("Unexpected success for pending response");
        } catch(java.io.IOException expected) { assert !(expected instanceof Reader.AccessRefused); }
        System.out.println("PASS HTTP 200/202 verification, first instructions, Back and explicit retry");
    }

    public static void main(String[] args) throws Exception {
        refusals();
        verification();
        continuation();
        siteSearch();
        popovers();
        for(int level=1;level<=6;level++) {
            String tag="H"+level;
            Reader.Page headings=Reader.parse("<"+tag+"><a href='/x'>Titel</a></"+tag+">"
                +"<p><h0>A</h0><h7>B</h7><h10>C</h10></p>","https://town.test/");
            assert headings.rows.size()==2;
            assert headings.rows.get(0).heading && headings.rows.get(0).link.equals("https://town.test/x");
            assert !headings.rows.get(1).heading && headings.rows.get(1).text.equals("ABC");
        }
        assert Reader.address(" example.org ").equals("https://example.org");
        for(String bad:new String[]{"","file:///tmp/x","http://example.org","https://user@example.org","javascript:bad","//example.org","https://a:70000"}) {
            try { Reader.address(bad); throw new AssertionError(bad); } catch(IllegalArgumentException expected){}
        }
        assert Reader.SearchEngine.fromSetting(null)==Reader.SearchEngine.Mojeek;
        assert Reader.SearchEngine.fromSetting("other")==Reader.SearchEngine.Mojeek;
        String[] prefixes={"https://www.mojeek.com/search?q=","https://www.qwant.com/?q=",
            "https://html.duckduckgo.com/html/?q=","https://www.google.com/search?q="};
        lockedQueries(prefixes);
        for(Reader.SearchEngine engine:Reader.SearchEngine.values()){
            String prefix=prefixes[engine.ordinal()];
            assert Reader.SearchEngine.fromSetting(engine.name())==engine;
            assert engine.destination(" röda hus & C++ #1 ").equals(prefix+"r%C3%B6da%20hus%20%26%20C%2B%2B%20%231");
            assert engine.destination("1 + 1 = 2").equals(prefix+"1%20%2B%201%20%3D%202");
            assert engine.destination("bibliotek").equals(prefix+"bibliotek");
            assert engine.destination("finns det 50% rabatt?").equals(prefix+"finns%20det%2050%25%20rabatt%3F");
            for(String phrase:new String[]{"kl. 17:20", "EU:s regler", "0,5% ränta"})
                assert engine.destination(phrase).startsWith(prefix):phrase;
            for(String protectedInput:new String[]{"https://user:pass@example.org","user@example.org","file:///Users/jane/secret",
                    "token=abc","25% token=abc","25% alice@company.test","API:secret 3/4","25% /private/data",
                    "abc%20secret words","finns %20secret","kl. abc%20secret","C:\\Users\\test","kl. https://a.test","mailto:person@example.org",
                    "example.org/path?key=private","localhost:8080/a","https://example.org/a 3/4",
                    "https://example.org/?q=25%25","www. example.org"}){
                assert !Reader.isQuery(protectedInput);
                try{assert !engine.destination(protectedInput).startsWith(prefix);}
                catch(IllegalArgumentException rejected){}
            }
            for(String u:new String[]{"localhost","localhost:8080/a","example.org","example.org/a?b=c#d","127.0.0.1","[::1]:8080","intranet/person"})
                assert engine.destination(u).equals("https://"+u):u;
            for(String invalid:new String[]{" ","file:///x","https://user:pass@example.org","http://example.org",
                     "mailto:a@b","user@example.org","javascript:bad","token=secret","/tmp/x","foo\nbar","abc\\def","å".repeat(900)}){
                try{engine.destination(invalid);throw new AssertionError(invalid);} catch(IllegalArgumentException expected){}
            }
        }
        Reader.Page p=Reader.parse("<h1>Hej</h1><p>Här <a href='/a'>är</a> text.</p><script>hidden</script><a href='javascript:x'>B</a>","https://example.org/b");
        assert p.rows.get(0).heading;
        assert p.rows.get(2).link.equals("https://example.org/a");
        assert p.rows.size()==5 && p.rows.get(4).link.isEmpty();
        String list="<form method='post'><h1>Träffar</h1><input value='draft'><textarea>draft</textarea>"
            +"<button>Send</button><select><option>draft</option></select><output>draft</output>"
            +"<template><base href='/other/'><a href='x'>Hidden</a></template>"
            +"<a href='book'>Bibliotek</a><a href='?page=2'>Nästa</a>"
            +"<a href='javascript:submit()'>Script</a></form>";
        Reader.Page results=Reader.parse(list,"https://library.test/result/page");
        assert results.rows.size()==4;
        assert results.rows.get(0).heading && results.rows.get(0).text.equals("Träffar");
        assert results.rows.get(1).text.equals("Bibliotek") && results.rows.get(1).link.equals("https://library.test/result/book");
        assert results.rows.get(2).link.equals("https://library.test/result/page?page=2");
        assert results.rows.get(3).link.isEmpty();
        Reader.Page activeBase=Reader.parse("<base href='/correct/'>"+list,"https://library.test/result/page");
        assert activeBase.rows.get(1).link.equals("https://library.test/correct/book");
        String root="https://library.test/result/page";
        String remote="<base href='https://static.test/books/'><a href='book'>Book</a>";
        String local="<base href='/search/'><a href='book'>Book</a>";
        String denied="<meta http-equiv='Content-Security-Policy' content=\"base-uri 'none'\">";
        String same="<meta http-equiv='Content-Security-Policy' content=\"base-uri 'self'\">";
        String fallback="https://library.test/result/book";
        assert Reader.parse(remote,root).rows.get(0).link.equals("https://static.test/books/book");
        assert Reader.parse(denied+local,root).rows.get(0).link.equals(fallback);
        assert Reader.parse(same+remote,root).rows.get(0).link.equals(fallback);
        assert Reader.parse(same+local,root).rows.get(0).link.equals("https://library.test/search/book");
        assert Reader.parse("<template>"+denied+"</template>"+remote,root).rows.get(0).link.equals("https://static.test/books/book");
        for(String rule:new String[]{"base-uri 'none'","BASE-URI 'self', base-uri 'none'","base-uri","base-uri https:"}){
            assert Reader.parse(local,root,List.of(rule)).rows.get(0).link.equals(fallback);
        }
        assert Reader.parse(remote,root,List.of("default-src 'none'")).rows.get(0).link.equals("https://static.test/books/book");
        assert Reader.parse(remote,root,List.of("base-uri 'self'")).rows.get(0).link.equals(fallback);
        assert Reader.parse(local,root,List.of("base-uri 'self'", "base-uri 'none'")).rows.get(0).link.equals(fallback);
        assert Reader.parse(denied+local,root,List.of("base-uri 'self'")).rows.get(0).link.equals(fallback);
        assert Reader.parse(remote.replace("static.test","library.test:443"),root,List.of("base-uri 'self'")).rows.get(0).link.endsWith("/books/book");
        assert Reader.parse(remote.replace("static.test","library.test:8443"),root,List.of("base-uri 'self'")).rows.get(0).link.equals(fallback);
        assert Reader.parse("<base href=''>"+remote,root).rows.get(0).link.equals(fallback);
        Reader.Tab t=new Reader.Tab();
        t.submit("bibliotek",Reader.SearchEngine.Mojeek);
        assert t.query().equals("bibliotek");
        t.history.set(t.position,"https://example.org/redirect?secret=private");
        assert t.query().equals("bibliotek");
        t.submit("example.org",Reader.SearchEngine.Qwant);
        assert t.query().isEmpty();
        t.position--;
        assert t.query().equals("bibliotek");
        t.visit("https://example.org/other");
        assert t.query().isEmpty();
        t=new Reader.Tab();
        t.visit("a"); t.visit("b"); t.position--; t.visit("c");
        assert t.current().equals("c") && t.history.size()==2;
        t.position=-1;
        assert t.current().isEmpty();
    }
}
