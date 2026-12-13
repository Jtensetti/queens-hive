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

    public static void main(String[] args) throws Exception {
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
