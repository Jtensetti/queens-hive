package io.tensetti.hive;

import org.jsoup.Jsoup;
import org.jsoup.nodes.*;
import org.jsoup.select.NodeVisitor;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/** Read-only navigation. HTML is converted to inert text and explicit HTTPS links. */
public final class Reader {
    static final int LIMIT = 2_000_000;
    public static final class Row {
        public final String text, link;
        public final boolean heading;
        Row(String t, String l, boolean h) { text=t; link=l; heading=h; }
    }
    public static final class Page {
        public final String url, title;
        public final List<Row> rows = new ArrayList<>();
        Page(String u,String t){ url=u; title=t; }
    }
    public static final class Tab {
        public final ArrayList<String> history=new ArrayList<>();
        private final ArrayList<String> queries=new ArrayList<>();
        public int position=-1;
        public String current(){return position<0 ? "" : history.get(position);}
        public String query(){return position<0 ? "" : queries.get(position);}
        public void visit(String url){visit(url,"");}
        public void submit(String input,SearchEngine engine){
            visit(engine.destination(input),isQuery(input)?input.trim():"");
        }
        private void visit(String url,String query){
            if (url.equals(current())) {
                if(position>=0)queries.set(position,query);
                return;
            }
            history.subList(position+1,history.size()).clear();
            queries.subList(position+1,queries.size()).clear();
            history.add(url);queries.add(query);
            if(history.size()>100) {history.remove(0);queries.remove(0);}
            position=history.size()-1;
        }
    }
    public enum SearchEngine {
        Mojeek("https://www.mojeek.com/search?q="),
        Qwant("https://www.qwant.com/?q="),
        DuckDuckGo("https://html.duckduckgo.com/html/?q="),
        Google("https://www.google.com/search?q=");

        final String prefix;
        SearchEngine(String prefix){this.prefix=prefix;}
        public static SearchEngine fromSetting(String name){
            for(SearchEngine engine:values()) if(engine.name().equals(name)) return engine;
            return Mojeek;
        }
        // Only explicit input from the address field may become a query. Links,
        // redirects and history must pass the URL check without search fallback.
        public String destination(String input){
            String value=input.trim();
            if(value.isEmpty() || value.length()>4096 || input.matches("(?s).*\\p{Cntrl}.*")) throw new IllegalArgumentException();
            if(!isQuery(value)) return address(value);
            StringBuilder result=new StringBuilder(prefix);
            final String hex="0123456789ABCDEF";
            for(byte b:value.getBytes(StandardCharsets.UTF_8)){
                int c=b&255;
                if((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||"-._~".indexOf(c)>=0) result.append((char)c);
                else result.append('%').append(hex.charAt(c>>4)).append(hex.charAt(c&15));
            }
            return address(result.toString());
        }
    }

    private static final Pattern QUANTITY_OR_INFLECTION = Pattern.compile(
        "(?:[0-9]+/[0-9]+|[0-9]+(?:[.,][0-9]+)?%|[0-9]{1,2}:[0-5][0-9]|\\p{Lu}{1,5}:\\p{Ll}{1,2})[?,!]?");
    private static final Pattern ABBREVIATION = Pattern.compile("(?:\\p{L}{1,4}\\.)++");

    public static boolean isQuery(String raw){
        String s=raw.trim();
        if(s.isEmpty() || s.startsWith("~") || s.startsWith("#") || s.startsWith("?")) return false;
        if(s.contains("\\") || s.contains("@") || s.replace(" = "," ").contains("=")) return false;
        String[] words=s.split("\\s+");
        String first=words[0];
        if(first.equalsIgnoreCase("localhost")) return false;
        if(!s.contains("/") && !s.contains(":") && !first.contains(".") && !s.contains("%")) return true;

        // Only a multiword phrase may use address punctuation in a quantity or abbreviation.
        // Check every word so a fraction cannot turn a pasted URL or path into a search.
        if(words.length<2 || s.contains("=")) return false;
        for(int i=0;i<words.length;i++){
            String word=words[i];
            if(word.contains("/") || word.contains(":") || word.contains("%")){
                if(!QUANTITY_OR_INFLECTION.matcher(word).matches()) return false;
            } else if(i==0 && word.contains(".")){
                if(word.equalsIgnoreCase("www.") || !ABBREVIATION.matcher(word).matches()) return false;
            }
        }
        return true;
    }

    public static String address(String raw) {
        String s=raw.trim();
        if(s.isEmpty() || s.length()>4096 || s.startsWith("/") || s.contains("\\")) throw new IllegalArgumentException();
        URI uri=URI.create(s.contains("://") ? s : "https://"+s);
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost()==null || uri.getRawUserInfo()!=null
            || uri.getPort()>65535 || uri.getPort()==0 || uri.getRawAuthority().endsWith(":")) throw new IllegalArgumentException();
        return uri.toASCIIString();
    }

    public static Page load(String raw) throws IOException {
        String url=address(raw);
        for(int i=0;i<6;i++) {
            HttpsURLConnection c=(HttpsURLConnection)new URL(url).openConnection();
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setConnectTimeout(8000);
            c.setReadTimeout(10000);
            c.setRequestProperty("Accept","text/html,text/plain");
            c.setRequestProperty("User-Agent","QueensHiveReader/0.1");
            try {
                int status=c.getResponseCode();
                if(status==301||status==302||status==303||status==307||status==308) {
                    String target=c.getHeaderField("Location");
                    if(target==null) throw new IOException();
                    url=address(URI.create(url).resolve(target).toString());
                    continue;
                }
                if(status!=200 || c.getContentLengthLong()>LIMIT) throw new IOException();
                String mime=String.valueOf(c.getContentType()).split(";")[0].trim().toLowerCase(Locale.ROOT);
                if(!mime.equals("text/html")&&!mime.equals("text/plain")) throw new IOException();
                try(InputStream input=c.getInputStream()){
                    ByteArrayOutputStream data=new ByteArrayOutputStream();
                    byte[] buf=new byte[8192];
                    int n;
                    while ((n=input.read(buf))!=-1) {
                        if(data.size()+n>LIMIT || Thread.currentThread().isInterrupted()) throw new IOException();
                        data.write(buf,0,n);
                    }
                    String html=data.toString("UTF-8");
                    if(mime.equals("text/plain")) html="<pre>"+Entities.escape(html)+"</pre>";
                    List<String> policies=new ArrayList<>();
                    for(var header:c.getHeaderFields().entrySet()) {
                        if("Content-Security-Policy".equalsIgnoreCase(header.getKey())) policies.addAll(header.getValue());
                    }
                    return parse(html,url,policies);
                }
            } finally { c.disconnect(); }
        }
        throw new IOException();
    }

    static Page parse(String html,String url) {
        return parse(html,url,java.util.Collections.emptyList());
    }

    private static boolean permitsBase(String url,String candidate,List<String> policies) {
        URI from=URI.create(url),to=URI.create(candidate);
        boolean same=from.getHost().equalsIgnoreCase(to.getHost())
            && (from.getPort()==-1?443:from.getPort())==(to.getPort()==-1?443:to.getPort());
        // Every enforced directive must permit the candidate. Unimplemented
        // source expressions cannot grant a base URL in the reader.
        for(String policy:policies) for(String part:policy.split("[;,]")){
            String[] tokens=part.trim().toLowerCase(Locale.ROOT).split("\\s+");
            if(tokens[0].equals("base-uri") && !(same && java.util.Arrays.asList(tokens).contains("'self'"))) return false;
        }
        return true;
    }

    static Page parse(String html,String url,List<String> headers) {
        Document doc=Jsoup.parse(html,url);
        // A form can wrap the entire results page. Keep ordinary links and headings,
        // never render fields or submit controls, and never submit the form.
        doc.select("script,style,template,iframe,object,svg").remove();
        // jsoup can select a base URL from a template before its removal.
        doc.setBaseUri(url);
        List<String> policies=new ArrayList<>(headers);
        for(Element meta:doc.select("meta[http-equiv]")) {
            if("content-security-policy".equalsIgnoreCase(meta.attr("http-equiv").trim())) policies.add(meta.attr("content"));
        }
        doc.select("[hidden],input,textarea,select,button,datalist,output").remove();
        Element base=doc.selectFirst("base[href]");
        if(base!=null) {
            String resolved=base.absUrl("href");
            if(resolved.startsWith("https://")) try {
                String candidate=address(resolved);
                if(permitsBase(url,candidate,policies)) doc.setBaseUri(candidate);
            } catch(IllegalArgumentException ignored) { /* Keep the document URL. */ }
        }
        String title=doc.title();
        Page page=new Page(url,title.isEmpty()?URI.create(url).getHost():title.substring(0,Math.min(title.length(),96)));
        doc.body().traverse(new NodeVisitor(){
            final StringBuilder buffer=new StringBuilder();
            String link="";
            boolean heading;
            void flush() {
                String text=buffer.toString().trim();
                buffer.setLength(0);
                if (!text.isEmpty() && page.rows.size()<500) page.rows.add(new Row(text,link,heading));
            }
            public void head(Node n,int depth) {
                if(n instanceof TextNode) buffer.append(((TextNode)n).text());
                if(!(n instanceof Element)) return;
                Element e=(Element)n;
                String tag=e.normalName();
                if(e.isBlock()||tag.equals("br")||tag.equals("a")) flush();
                if(tag.matches("h[1-6]")) heading=true;
                if(tag.equals("a") && e.hasAttr("href")) {
                    String target=e.absUrl("href");
                    if(target.startsWith("https://")) try { link=address(target); } catch(IllegalArgumentException ignored){}
                }
            }
            public void tail(Node n,int depth) {
                if(!(n instanceof Element)) return;
                Element e=(Element)n;
                if(e.isBlock()||e.normalName().equals("a")) flush();
                if(e.normalName().equals("a")) link="";
                if(e.normalName().matches("h[1-6]")) heading=false;
            }
        });
        return page;
    }
}
