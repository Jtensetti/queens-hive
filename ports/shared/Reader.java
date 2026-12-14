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

/** Inert HTML, explicit HTTPS links and single-field, same-origin GET searches. */
public final class Reader {
    static final int LIMIT = 2_000_000;
    private static final int ROW_LIMIT = 500;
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
        public final List<Row> panels = new ArrayList<>();
        private boolean panelPrompt;
        private int panelRowsSeen;
        SiteSearch siteSearch;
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
    private static final Pattern WHITESPACE=Pattern.compile("[\\p{Z}\\s]+");
    private static String normalized(String text){
        return WHITESPACE.matcher(text).replaceAll(" ").trim().toLowerCase(Locale.ROOT);
    }
    private static boolean verificationText(String value){
        String text=normalized(value);
        return text.contains("verify you are human") || text.contains("made by a human") ||
               text.contains("verify that you are") || text.contains("verifiera att du är") ||
               text.contains("bekräfta att du är");
    }
    private static boolean verificationPrompt(Page page,int status){
        String title=normalized(page.title);
        if(Arrays.asList("captcha","recaptcha","hcaptcha","captcha verification","captcha required",
            "verify you are human","please verify you are human","verify that you are human",
            "verifiera att du är människa","verifiera att du är en människa",
            "bekräfta att du är människa","bekräfta att du är en människa").contains(title)) return true;
        if(status==202 && title.contains("captcha")) return true;
        if(status!=202 && !title.contains("captcha")) return false;
        if(page.panelPrompt) return true;
        for(int i=0;i<Math.min(80,page.rows.size());i++) {
            Row row=page.rows.get(i);
            if(row.link.isEmpty() && verificationText(row.text)) return true;
        }
        return false;
    }
    static Page checkedPage(Page page,int status,boolean search) throws IOException {
        if((search || !page.panels.isEmpty()) && (status==200 || status==202) && verificationPrompt(page,status)) {
            if(!search) checkStatus(status);
            page.verification=search;
            page.siteSearch=null;
            page.panels.clear();
        } else checkStatus(status);
        return page;
    }
    enum Request { PAGE, PROVIDER, SITE }
    public static final class Tab {
        // Remember refusals per entry. Switching tabs or going Back must not
        // resubmit a blocked search. Only Reload or a new submission retries.
        private static final class Entry {
            final String query;
            final Request request;
            String refusal;
            Entry(String query,Request request){this.query=query;this.request=request;}
        }
        public final ArrayList<String> history=new ArrayList<>();
        private final ArrayList<Entry> entries=new ArrayList<>();
        public int position=-1;
        public String current(){return position<0 ? "" : history.get(position);}
        public String query(){return position<0 ? "" : entries.get(position).query;}
        Request request(){return position<0 ? Request.PAGE : entries.get(position).request;}
        String refusal(){return position<0 ? null : entries.get(position).refusal;}
        void refuse(AccessRefused error){
            entries.get(position).refusal=error.advice+(query().isEmpty() ? "" :
                " Du kan välja Byt sökmotor och sedan trycka på Sök.");
        }
        String loaded(Page page){
            // Only the first view may display the response. A challenge URL
            // can contain a token, so keep the original search for Reload.
            if(page.verification) refuse(new AccessRefused("Webbplatsen kräver verifiering. Läsläget kan inte genomföra den."));
            else history.set(position,page.url);
            // The address field belongs to the displayed document, even
            // when history and explicit retries must use the original URL.
            return page.url;
        }
        void retry(){if(position>=0)entries.get(position).refusal=null;}
        public void visit(String url){visit(url,"",Request.PAGE);}
        public void submit(String input,SearchEngine engine){
            if(isQuery(input)) visit(engine.destination(input),input.trim(),Request.PROVIDER);
            else visit(engine.destination(input));
        }
        void searchSite(SiteSearch form,String input){
            if(!form.source.equals(current()) || refusal()!=null) throw new IllegalArgumentException();
            visit(form.destination(input),"",Request.SITE);
        }
        public void follow(String url,boolean continuation){
            if(!continuation || position<0) {visit(url);return;}
            clearForward();
            history.set(position,url);
            entries.set(position,new Entry("",Request.PAGE));
        }
        private void clearForward(){
            history.subList(position+1,history.size()).clear();
            entries.subList(position+1,entries.size()).clear();
        }
        private void visit(String url,String query,Request request){
            if (url.equals(current())) {
                if(position>=0)entries.set(position,new Entry(query,request));
                return;
            }
            clearForward();
            history.add(url);entries.add(new Entry(query,request));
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
            return address(prefix+encode(value,false));
        }
    }

    private static String encode(String value,boolean form){
        final String hex="0123456789ABCDEF", punctuation=form?"-._*":"-._~";
        StringBuilder result=new StringBuilder();
        for(byte b:value.getBytes(StandardCharsets.UTF_8)){
            int c=b&255;
            if((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||punctuation.indexOf(c)>=0) result.append((char)c);
            else if(form && c==' ') result.append('+');
            else result.append('%').append(hex.charAt(c>>4)).append(hex.charAt(c&15));
        }
        return result.toString();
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
        return load(raw,Request.PAGE);
    }

    static String redirect(String url,String target,Request request) throws IOException {
        URI from=URI.create(url);
        String next=address(from.resolve(target).toString());
        if(request==Request.SITE && !sameOrigin(from,URI.create(next)))
            throw new AccessRefused("Sökningen stoppades eftersom webbplatsen vill skicka den till en annan adress.");
        return next;
    }

    static Page load(String raw,Request request) throws IOException {
        String url=address(raw);
        boolean search=request!=Request.PAGE;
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
                    url=redirect(url,target,request);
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

    private static boolean permitsOffer(List<String> policies,boolean form) {
        for(String header:policies) for(String policy:header.split(",",-1)){
            if(!policy.matches("[\\t -~]+")) return false;
            HashSet<String> seen=new HashSet<>();
            for(String part:policy.split(";")){
                String directive=part.trim();
                if(directive.isEmpty()) continue;
                String name=directive.split("[ \\t]+",2)[0].toLowerCase(Locale.ROOT);
                if(!LINK_DIRECTIVES.contains(name) || !seen.add(name)) return false;
                if(form && name.equals("form-action")){
                    List<String> sources=Arrays.asList(directive.toLowerCase(Locale.ROOT).split("[ \\t]+"));
                    if(!sources.contains("'self'") || sources.contains("'none'")) return false;
                }
            }
            if(seen.isEmpty()) return false;
        }
        return true;
    }

    // Expose an empty native field. Never import a default value, a hidden
    // parameter or an arbitrary submitter from the document.
    static final class SiteSearch {
        private final String source, prefix;
        final String label;
        private SiteSearch(String source,String action,String name){
            this.source=source;
            prefix=action+"?"+name+"=";
            label="Sök på "+URI.create(source).getRawAuthority();
        }
        String destination(String input){
            if(input.length()>4096 || input.getBytes(StandardCharsets.UTF_8).length>4096 ||
                input.matches("(?s).*[\\p{Cc}\\p{Cf}].*")) throw new IllegalArgumentException();
            String value=input.replaceAll("\\A\\p{Z}+|\\p{Z}+\\z","");
            if(value.isEmpty()) throw new IllegalArgumentException();
            return address(prefix+encode(value,true));
        }
    }

    private static boolean plainControl(Element e){
        if(e.closest("[hidden],[inert],[disabled],[style],[aria-hidden=true],[aria-disabled=true],"+
                "[popover],[popovertarget],[popovertargetaction],"+
                "noscript,datalist,details,dialog,a,svg,math,output")!=null) return false;
        for(Attribute attribute:e.attributes()){
            String key=attribute.getKey();
            if(key.startsWith("on") || key.startsWith("form")) return false;
        }
        return true;
    }

    private static SiteSearch searchForm(Element form,String url){
        if(!plainControl(form) || form.hasAttr("target") || form.hasAttr("novalidate") || form.closest("button,select,template,object,iframe")!=null ||
           form.hasAttr("method") && !form.attr("method").equalsIgnoreCase("get") ||
           form.hasAttr("accept-charset") && !form.attr("accept-charset").equalsIgnoreCase("utf-8") ||
           form.hasAttr("enctype") && !form.attr("enctype").equalsIgnoreCase("application/x-www-form-urlencoded")) return null;
        String name=null;
        boolean submitter=false;
        for(Element e:form.select("input,button,select,textarea,output,datalist")){
            if(!plainControl(e)) return null;
            String type=e.attr("type").toLowerCase(Locale.ROOT);
            boolean input=e.normalName().equals("input");
            if(input && (type.equals("search") || ((type.isEmpty() || type.equals("text")) && form.attr("role").equalsIgnoreCase("search")))){
                if(name!=null || e.closest("button")!=null || e.is("[readonly],[dirname],[list],[pattern],[minlength],[maxlength],[multiple]")) return null;
                name=e.attr("name");
                if(!name.matches("[A-Za-z_][A-Za-z_0-9.-]{0,63}")) return null;
            } else if((input && type.equals("submit")) || (e.normalName().equals("button") && (type.isEmpty() || type.equals("submit")))){
                if(submitter || e.hasAttr("name")) return null;
                submitter=true;
            } else return null;
        }
        if(name==null) return null;
        String action=form.attr("action");
        if(!action.matches("[!-~]{0,4096}") || action.startsWith("//") || action.contains("?") || action.contains("#")) return null;
        try {
            URI source=URI.create(address(url));
            URI target=action.isEmpty()?URI.create(url.split("[?#]",2)[0]):source.resolve(action);
            if(!"https".equalsIgnoreCase(target.getScheme()) || target.getHost()==null || !sameOrigin(source,target)) return null;
            String path=target.toASCIIString()+(target.getRawPath().isEmpty()?"/":"");
            return new SiteSearch(url,address(path),name);
        } catch(IllegalArgumentException invalid){return null;}
    }

    private static final Pattern FORM=Pattern.compile("(?i)<form[\\s>/]");
    private static final int ERROR_LIMIT=64;
    private static SiteSearch findSearch(Document doc,String url,List<String> headers,Parser parser){
        if(parser.getErrors().size()>=ERROR_LIMIT || doc.selectFirst("base,[form],form object,form template,form script,form iframe")!=null ||
            !permitsOffer(headers,true)) return null;
        for(Element meta:doc.select("meta[http-equiv]"))
            if(!"content-type".equalsIgnoreCase(meta.attr("http-equiv").trim())) return null;
        SiteSearch found=null;
        for(Element form:doc.body().select("form")){
            SiteSearch candidate=searchForm(form,url);
            if(candidate==null) continue;
            // Unrelated broken markup in an article must not disable a valid
            // search. Reject repairs (including duplicate attributes) inside it.
            Range start=form.sourceRange(),end=form.endSourceRange();
            if(!start.isTracked() || !end.isTracked() || end.isImplicit() || start.endPos()>end.startPos()) return null;
            for(var error:parser.getErrors())
                if(error.getPosition()>=start.startPos() && error.getPosition()<=end.endPos()) return null;
            // A responsive page can repeat the very same form for two widths.
            if(found!=null && !found.prefix.equals(candidate.prefix)) return null;
            found=candidate;
        }
        return found;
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
            if(element.hasAttr("hidden") || element.hasAttr("popover")) return null;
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
        if(content.length()>8192 || !permitsOffer(policies,false)) return;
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

    // jsoup normalizes HTML tag names. Avoid compiling a regex twice per element.
    private static boolean headingTag(String tag){
        return tag.length()==2 && tag.charAt(0)=='h' && tag.charAt(1)>='1' && tag.charAt(1)<='6';
    }

    private static final Pattern POPOVER=Pattern.compile("(?i)\\spopover[\\s=/>]");
    private static final Pattern HIDDEN_STYLE=Pattern.compile(
        "(?i)(?:^|;)\\s*(?:display\\s*:\\s*none|visibility\\s*:\\s*(?:hidden|collapse))\\s*(?:!\\s*important)?\\s*(?:;|$)");

    // Each panel has its own inline text, link and heading context. Returning
    // to the enclosing element resumes its text without borrowing its URL.
    private static final class Flow {
        final Flow outer;
        final Element panel;
        final StringBuilder buffer=new StringBuilder();
        String link="";
        boolean heading;
        Flow(Flow outer,Element panel){this.outer=outer;this.panel=panel;}
        void flush(Page page) {
            String text=buffer.toString().trim();
            buffer.setLength(0);
            if(text.isEmpty()) return;
            if(outer!=null){
                // Check the first 80 rows independently, before the article
                // can displace them. Use the same status/title gates as iOS.
                if(page.panelRowsSeen++<80 && link.isEmpty() && verificationText(text)) page.panelPrompt=true;
                if(page.rows.size()+page.panels.size()<ROW_LIMIT)
                    page.panels.add(new Row(text,link,heading));
            } else if(page.rows.size()<ROW_LIMIT){
                // Later article rows displace the last menu rows first.
                if(page.rows.size()+page.panels.size()==ROW_LIMIT)
                    page.panels.remove(page.panels.size()-1);
                page.rows.add(new Row(text,link,heading));
            }
        }
    }

    static Page parse(String html,String url,List<String> headers) {
        // jsoup drops duplicate attributes. Reject ambiguous offers.
        boolean hasForm=FORM.matcher(html).find();
        // Forms already need source ranges. Avoid rescanning the entire HTML
        // (including scripts and styles) on those pages.
        boolean track=hasForm || POPOVER.matcher(html).find();
        Parser parser=Parser.htmlParser().setTrackErrors(hasForm?ERROR_LIMIT:1).setTrackPosition(track);
        Document doc=parser.parseInput(html,url);
        Element refresh=parser.getErrors().isEmpty()?refreshMeta(doc):null;
        SiteSearch search=hasForm?findSearch(doc,url,headers,parser):null;
        // A form can wrap the entire results page. Preserve links and headings
        // even when we cannot safely offer a native search.
        doc.select("script,style,template,iframe,object,svg").remove();
        // jsoup can select a base URL from a template before its removal.
        doc.setBaseUri(url);
        List<String> policies=new ArrayList<>(headers);
        for(Element meta:doc.select("meta[http-equiv]")) {
            if("content-security-policy".equalsIgnoreCase(meta.attr("http-equiv").trim())) policies.add(meta.attr("content"));
        }
        doc.select("[hidden],input,textarea,select,button,datalist,output").remove();
        boolean hasPanel=track && doc.selectFirst("[popover]")!=null;
        Element base=doc.selectFirst("base[href]");
        if(hasPanel && base!=null && base.closest("[popover]")!=null){
            base=null;
            for(Element candidate:doc.select("base[href]")){
                if(candidate.closest("[popover]")==null){base=candidate;break;}
            }
        }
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
            Flow flow=new Flow(null,null);
            int inactive=-1;
            public void head(Node n,int depth) {
                if(n instanceof TextNode && (flow.outer==null || inactive<0))
                    flow.buffer.append(((TextNode)n).text());
                if(!(n instanceof Element)) return;
                Element e=(Element)n;
                String tag=e.normalName();
                if(hasPanel){
                    if(inactive<0 && (e.hasAttr("inert") || "true".equalsIgnoreCase(e.attr("aria-hidden")) ||
                            tag.equals("math") || e.hasAttr("style") && HIDDEN_STYLE.matcher(e.attr("style")).find()))
                        inactive=depth;
                    // Do not move an entire article into a malformed, unclosed panel.
                    if(e.hasAttr("popover") && !tag.equals("body") && e.endSourceRange().isTracked()
                            && !e.endSourceRange().isImplicit()){
                        if(flow.outer!=null) flow.flush(page);
                        flow=new Flow(flow,e);
                    }
                }
                if(e.isBlock()||tag.equals("br")||tag.equals("a")) flow.flush(page);
                if(headingTag(tag)) flow.heading=true;
                if(tag.equals("a") && e.hasAttr("href")) {
                    String target=e.absUrl("href");
                    if(target.startsWith("https://")) try { flow.link=address(target); } catch(IllegalArgumentException ignored){}
                }
            }
            public void tail(Node n,int depth) {
                if(!(n instanceof Element)) return;
                Element e=(Element)n;
                String tag=e.normalName();
                if(e.isBlock()||tag.equals("a")) flow.flush(page);
                if(tag.equals("a")) flow.link="";
                if(headingTag(tag)) flow.heading=false;
                if(e==flow.panel){
                    flow.flush(page);
                    flow=flow.outer;
                }
                if(inactive==depth) inactive=-1;
            }
        });
        if(page.rows.isEmpty() && page.panels.isEmpty() && refresh!=null) offerContinuation(page,refresh,policies);
        if(search!=null && !verificationPrompt(page,202)) page.siteSearch=search;
        return page;
    }
}
