package io.tensetti.hive;

import org.jsoup.nodes.*;
import org.jsoup.parser.Parser;
import org.jsoup.select.NodeVisitor;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Read-only navigation. HTML is converted to inert text and explicit HTTPS links. */
public final class Reader {
    static final int LIMIT = 2_000_000;
    public static final class Row {
        public final String text, link;
        public final boolean heading;
        public final boolean continuation;
        Row(String t, String l, boolean h) { this(t,l,h,false); }
        private Row(String t, String l, boolean h, boolean c) { text=t; link=l; heading=h; continuation=c; }
    }
    public static final class Page {
        public final String url, title;
        public final List<Row> rows = new ArrayList<>();
        boolean verification;
        Page(String u,String t){ url=u; title=t; }
    }
    static final class AccessRefused extends IOException {
        final String advice;
        AccessRefused(String advice){this.advice=advice;}
    }
    static void checkStatus(int status) throws IOException {
        if(status==403) throw new AccessRefused("Webbplatsen nekade åtkomst.");
        if(status==429) throw new AccessRefused("Webbplatsen har fått för många förfrågningar. Försök igen senare.");
        if(status!=200) throw new IOException();
    }
    // Keep in sync with native/Model.swift. An article or search about
    // CAPTCHA is not a request for verification. Do not join separate rows.
    private static String normalized(String text){
        return text.replaceAll("[\\p{Z}\\s]+"," ").trim().toLowerCase(Locale.ROOT);
    }
    private static boolean verificationPrompt(Page page,int status){
        String title=normalized(page.title);
        if(Arrays.asList("captcha","recaptcha","hcaptcha","captcha verification","captcha required",
            "verify you are human","please verify you are human","verify that you are human",
            "verifiera att du är människa","verifiera att du är en människa",
            "bekräfta att du är människa","bekräfta att du är en människa").contains(title)) return true;
        if(status==202 && title.contains("captcha")) return true;
        if(status!=202 && !title.contains("captcha")) return false;
        for(int i=0;i<Math.min(80,page.rows.size());i++) {
            Row row=page.rows.get(i);
            if(!row.link.isEmpty()) continue;
            String text=normalized(row.text);
            if(text.contains("verify you are human") || text.contains("made by a human") ||
               text.contains("verify that you are") || text.contains("verifiera att du är") ||
               text.contains("bekräfta att du är")) return true;
        }
        return false;
    }
    static Page checkedPage(Page page,int status,boolean search) throws IOException {
        if(search && (status==200 || status==202) && verificationPrompt(page,status)) {
            page.verification=true;
        } else checkStatus(status);
        return page;
    }
    public static final class Tab {
        // Remember refusals per entry. Switching tabs or going Back must not
        // resubmit a blocked search. Only Reload or a new submission retries.
        private static final class Entry {
            final String query;
            String refusal;
            Entry(String query){this.query=query;}
        }
        public final ArrayList<String> history=new ArrayList<>();
        private final ArrayList<Entry> entries=new ArrayList<>();
        public int position=-1;
        public String current(){return position<0 ? "" : history.get(position);}
        public String query(){return position<0 ? "" : entries.get(position).query;}
        String refusal(){return position<0 ? null : entries.get(position).refusal;}
        void refuse(AccessRefused error){
            entries.get(position).refusal=error.advice+(query().isEmpty() ? "" :
                " Du kan välja Byt sökmotor och sedan trycka på Sök.");
        }
        String loaded(Page page){
            // Only the first view may display the response. A challenge URL
            // can contain a token, so keep the original search for Reload.
            if(page.verification) refuse(new AccessRefused("Sökmotorn kräver verifiering. Läsläget kan inte skicka formulär."));
            else history.set(position,page.url);
            // The address field belongs to the displayed document, even
            // when history and explicit retries must use the original URL.
            return page.url;
        }
        void retry(){if(position>=0)entries.get(position).refusal=null;}
        public void visit(String url){visit(url,"");}
        public void submit(String input,SearchEngine engine){
            visit(engine.destination(input),isQuery(input)?input.trim():"");
        }
        public void follow(String url,boolean continuation){
            if(!continuation || position<0) {visit(url);return;}
            clearForward();
            history.set(position,url);
            entries.set(position,new Entry(""));
        }
        private void clearForward(){
            history.subList(position+1,history.size()).clear();
            entries.subList(position+1,entries.size()).clear();
        }
        private void visit(String url,String query){
            if (url.equals(current())) {
                if(position>=0)entries.set(position,new Entry(query));
                return;
            }
            clearForward();
            history.add(url);entries.add(new Entry(query));
            if(history.size()>100) {history.remove(0);entries.remove(0);}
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
        return load(raw,false);
    }

    static Page load(String raw,boolean search) throws IOException {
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
                if(status!=202 || !search) checkStatus(status);
                if(c.getContentLengthLong()>LIMIT) throw new IOException();
                String mime=String.valueOf(c.getContentType()).split(";")[0].trim().toLowerCase(Locale.ROOT);
                if(!mime.equals("text/html") && !(status==200 && mime.equals("text/plain"))) throw new IOException();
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
                    return checkedPage(parse(html,url,policies),status,search);
                }
            } finally { c.disconnect(); }
        }
        throw new IOException();
    }

    static Page parse(String html,String url) {
        return parse(html,url,java.util.Collections.emptyList());
    }

    private static boolean sameOrigin(URI from,URI to) {
        return from.getHost().equalsIgnoreCase(to.getHost())
            && (from.getPort()==-1?443:from.getPort())==(to.getPort()==-1?443:to.getPort());
    }

    private static boolean permitsBase(String url,String candidate,List<String> policies) {
        boolean same=sameOrigin(URI.create(url),URI.create(candidate));
        // Every enforced directive must permit the candidate. Unimplemented
        // source expressions cannot grant a base URL in the reader.
        for(String policy:policies) for(String part:policy.split("[;,]")){
            String[] tokens=part.trim().toLowerCase(Locale.ROOT).split("\\s+");
            if(tokens[0].equals("base-uri") && !(same && java.util.Arrays.asList(tokens).contains("'self'"))) return false;
        }
        return true;
    }

    // Keep in sync with host/csp.py allows_link_offer. A manual HTTPS link
    // needs no subresource grant. Never guess what an unknown policy permits.
    private static final List<String> LINK_DIRECTIVES=Arrays.asList((
        "default-src script-src script-src-elem script-src-attr connect-src img-src "+
        "style-src style-src-elem style-src-attr base-uri form-action font-src "+
        "frame-src child-src object-src worker-src media-src manifest-src frame-ancestors "+
        "upgrade-insecure-requests block-all-mixed-content report-to report-uri").split(" "));

    private static boolean permitsContinuation(List<String> policies) {
        for(String header:policies) for(String policy:header.split(",",-1)){
            if(!policy.matches("[\\t -~]+")) return false;
            HashSet<String> seen=new HashSet<>();
            for(String part:policy.split(";")){
                String directive=part.trim();
                if(directive.isEmpty()) continue;
                String name=directive.split("[ \\t]+",2)[0].toLowerCase(Locale.ROOT);
                if(!LINK_DIRECTIVES.contains(name) || !seen.add(name)) return false;
            }
            if(seen.isEmpty()) return false;
        }
        return true;
    }

    private static final Pattern CHALLENGE=Pattern.compile(
        "captcha|verif|challenge|robot|human|människa|just a moment|security check|säkerhetskontroll",
        Pattern.CASE_INSENSITIVE|Pattern.UNICODE_CASE);
    private static final Pattern REFRESH=Pattern.compile(
        "0+(?:\\.0+)?\\s*;\\s*url\\s*=\\s*(\\S+)",Pattern.CASE_INSENSITIVE);

    // Check the original document before removing forms, templates, media or
    // hidden elements. Script text is never interpreted, even as a URL.
    private static Element refreshMeta(Document doc) {
        Element refresh=null;
        boolean titled=false;
        for(Iterator<Element> it=doc.stream().iterator();it.hasNext();){
            Element element=it.next();
            if(element==doc) continue;
            if(element.hasAttr("hidden")) return null;
            switch(element.normalName()){
                case "html": case "head": case "body": case "noscript":
                    if(!element.ownText().isEmpty()) return null;
                    break;
                case "title":
                    if(titled || CHALLENGE.matcher(element.text()).find()) return null;
                    titled=true;
                    break;
                case "meta":
                    if(element.hasAttr("http-equiv")){
                        String name=element.attr("http-equiv").trim();
                        if("content-type".equalsIgnoreCase(name)) break;
                        if(refresh!=null || !"refresh".equalsIgnoreCase(name)) return null;
                        refresh=element;
                    }
                    break;
                case "script":
                    if(element.hasAttr("src")) return null;
                    break;
                default: return null;
            }
        }
        return refresh;
    }

    private static String documentPath(URI uri) {
        String path=uri.normalize().getPath();
        return path.isEmpty()?"/":path;
    }

    private static void offerContinuation(Page page,Element refresh,List<String> policies) {
        String content=refresh.attr("content").trim();
        if(content.length()>8192 || !permitsContinuation(policies)) return;
        Matcher match=REFRESH.matcher(content);
        if(!match.matches()) return;
        String ref=match.group(1);
        if(ref.length()>1 && (ref.startsWith("'") || ref.startsWith("\"")) && ref.charAt(0)==ref.charAt(ref.length()-1))
            ref=ref.substring(1,ref.length()-1);
        if(!ref.regionMatches(true,0,"https://",0,8) || ref.contains("'") || ref.matches("(?i).*[;,]url=.*")) return;
        try {
            URI from=URI.create(page.url),to=URI.create(address(ref));
            if(!to.toASCIIString().equals(ref) || !to.getRawAuthority().matches("[a-zA-Z0-9._:\\[\\]-]+")) return;
            if(sameOrigin(from,to) && documentPath(from).equals(documentPath(to))
                && Objects.equals(from.getQuery(),to.getQuery())) return;
            page.rows.add(new Row("Fortsätt till "+to.getRawAuthority(),to.toASCIIString(),false,true));
        } catch(IllegalArgumentException invalid) { /* No search or navigation fallback. */ }
    }

    static Page parse(String html,String url,List<String> headers) {
        // jsoup drops duplicate attributes. Reject ambiguous refresh markup.
        Parser parser=Parser.htmlParser().setTrackErrors(1);
        Document doc=parser.parseInput(html,url);
        Element refresh=parser.getErrors().isEmpty()?refreshMeta(doc):null;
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
        if(page.rows.isEmpty() && refresh!=null) offerContinuation(page,refresh,policies);
        return page;
    }
}
