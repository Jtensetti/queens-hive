package io.tensetti.hive;

public class ReaderTest {
    public static void main(String[] args) {
        assert Reader.address(" example.org ").equals("https://example.org");
        for(String bad:new String[]{"","file:///tmp/x","http://example.org","https://user@example.org","javascript:bad","//example.org","https://a:70000"}) {
            try { Reader.address(bad); throw new AssertionError(bad); } catch(IllegalArgumentException expected){}
        }
        assert Reader.SearchEngine.fromSetting(null)==Reader.SearchEngine.Mojeek;
        assert Reader.SearchEngine.fromSetting("other")==Reader.SearchEngine.Mojeek;
        String[] prefixes={"https://www.mojeek.com/search?q=","https://www.qwant.com/?q=",
            "https://html.duckduckgo.com/html/?q=","https://www.google.com/search?q="};
        for(Reader.SearchEngine engine:Reader.SearchEngine.values()){
            String prefix=prefixes[engine.ordinal()];
            assert Reader.SearchEngine.fromSetting(engine.name())==engine;
            assert engine.destination(" röda hus & C++ #1 ").equals(prefix+"r%C3%B6da%20hus%20%26%20C%2B%2B%20%231");
            assert engine.destination("1 + 1 = 2").equals(prefix+"1%20%2B%201%20%3D%202");
            assert engine.destination("bibliotek").equals(prefix+"bibliotek");
            assert engine.destination("finns det 50% rabatt?").equals(prefix+"finns%20det%2050%25%20rabatt%3F");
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
