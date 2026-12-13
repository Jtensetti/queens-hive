package io.tensetti.hive;

public class ReaderTest {
    public static void main(String[] args) {
        assert Reader.address(" example.org ").equals("https://example.org");
        for(String bad:new String[]{"","file:///tmp/x","http://example.org","https://user@example.org","javascript:bad","//example.org","https://a:70000"}) {
            try { Reader.address(bad); throw new AssertionError(bad); } catch(IllegalArgumentException expected){}
        }
        Reader.Page p=Reader.parse("<h1>Hej</h1><p>Här <a href='/a'>är</a> text.</p><script>hidden</script><a href='javascript:x'>B</a>","https://example.org/b");
        assert p.rows.get(0).heading;
        assert p.rows.get(2).link.equals("https://example.org/a");
        assert p.rows.size()==5 && p.rows.get(4).link.isEmpty();
        Reader.Tab t=new Reader.Tab();
        t.visit("a"); t.visit("b"); t.position--; t.visit("c");
        assert t.current().equals("c") && t.history.size()==2;
        t.position=-1;
        assert t.current().isEmpty();
    }
}
