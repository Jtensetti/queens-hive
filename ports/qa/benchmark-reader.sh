#!/usr/bin/env bash
# From the repository root, pass the previous revision, jsoup.jar, a folder
# containing HOST.html and HOST.headers per saved HTTPS root, then host names.
# No live requests. Use revisions with the same site search API.
set -eu
if [ "$#" -lt 4 ]; then
    echo "Usage: bash ports/qa/benchmark-reader.sh REV JSOUP_JAR FOLDER HOST..." >&2
    exit 2
fi
previous=$(git rev-parse --verify --end-of-options "$1^{commit}")
jar=$2
shift 2
echo "5be1ccd3228ae5fd6eed1bd6d827bac2bc65b91c20e9957d16ea65f739f15302  $jar" | sha256sum -c - >&2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git show "$previous:ports/shared/Reader.java" > "$work/previous"
sed 's/\<Reader\>/LegacyReader/g' "$work/previous" > "$work/LegacyReader.java"
cat > "$work/ReaderBenchmark.java" <<'JAVA'
package io.tensetti.hive;
import java.nio.file.*;
import java.util.*;
import java.lang.management.ManagementFactory;

public class ReaderBenchmark {
    record Sample(String host,String html,List<String> csp) {
        String url(){return "https://"+host+"/";}
        void check() {
            var a=LegacyReader.parse(html,url(),csp);
            var b=Reader.parse(html,url(),csp);
            if(!a.title.equals(b.title) || a.rows.size()!=b.rows.size() ||
                !Objects.equals(a.siteSearch==null?null:a.siteSearch.destination("å + b"),
                                b.siteSearch==null?null:b.siteSearch.destination("å + b")))
                throw new AssertionError(host);
            for(int i=0;i<a.rows.size();i++){
                var l=a.rows.get(i);
                var r=b.rows.get(i);
                if(!l.text.equals(r.text) || !l.link.equals(r.link) ||
                   l.heading!=r.heading || l.continuation!=r.continuation)
                    throw new AssertionError(host+" row "+i);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        var mx=(com.sun.management.ThreadMXBean)ManagementFactory.getThreadMXBean();
        if(!mx.isThreadAllocatedMemoryEnabled()) throw new UnsupportedOperationException();
        long id=Thread.currentThread().getId();
        var samples=new ArrayList<Sample>();
        for(int i=1;i<args.length;i++){
            String host=args[i];
            var headers=Files.readAllLines(Path.of(args[0],host+".headers")).stream()
                .filter(x->x.toLowerCase(Locale.ROOT).startsWith("content-security-policy:"))
                .map(x->x.substring(x.indexOf(':')+1).trim()).toList();
            var sample=new Sample(host,Files.readString(Path.of(args[0],host+".html")),headers);
            sample.check();
            samples.add(sample);
        }
        // Alternate implementations and rotate the page order in each pair.
        for(int j=-30;j<100;j++){
            for(int p=0;p<samples.size();p++){
                var s=samples.get((j+p+30)%samples.size());
                String url=s.url();
                for(int k=0;k<2;k++){
                    boolean current=(j+k)%2==0;
                    long bytes=mx.getThreadAllocatedBytes(id);
                    long start=System.nanoTime();
                    int rows=current?Reader.parse(s.html,url,s.csp).rows.size()
                                    :LegacyReader.parse(s.html,url,s.csp).rows.size();
                    long elapsed=System.nanoTime()-start;
                    bytes=mx.getThreadAllocatedBytes(id)-bytes;
                    if(j>=0)System.out.printf("%s %d %d %d %d %d%n",s.host,j,current?1:0,rows,elapsed,bytes);
                }
            }
        }
    }
}
JAVA
javac --release 17 -encoding UTF-8 -cp "$jar" -d "$work" ports/shared/Reader.java "$work"/*.java
echo "host pair current rows ns allocatedBytes" >&2
java -Xms256m -Xmx256m -cp "$work:$jar" io.tensetti.hive.ReaderBenchmark "$@"
