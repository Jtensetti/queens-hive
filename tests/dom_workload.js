// Identical workload in each engine. Measure inside the document with the same clock.
const queensWorkload = (() => {
    const count = 600, batch = 128;
    const keys = Array.from({length:batch}, (_, i) => "item-" + ((i*499+17) % (count+61)));
    const expected = keys.reduce((sum,key) => sum+(Number(key.slice(5))<count ? key.length : 0),0);
    return () => {
        let turns=0, sum=0;
        const start=Date.now();
        do {
            for (const key of keys) {
                const node=document.getElementById(key);
                if (node) sum+=node.id.length;
            }
            turns++;
        } while (Date.now()-start<32);
        const elapsed=Date.now()-start;
        if (sum!==turns*expected) throw new Error("ID lookup returned the wrong nodes");
        return {ops:turns*batch,ms:elapsed,checksum:sum};
    };
})();
