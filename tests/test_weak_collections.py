"""Ordinary invalid handles must behave as misses in weak collections."""
import unittest

from test_geometry import page


class WeakCollections(unittest.TestCase):
    def test_distinct_weak_keys_and_missing_values(self):
        source="""
        const obj={},sym=Symbol("private"),map=new WeakMap([[obj,1],[sym,2]]);
        const set=new WeakSet([obj,sym]);
        for (const key of [null,undefined,false,0,"",Symbol.for("shared"),{}]) {
            if (map.get(key)!==undefined || map.has(key) || set.has(key) ||
                    map.delete(key) || set.delete(key)) throw Error("unexpected weak key");
        }
        if (map.get(obj)!==1 || map.get(sym)!==2 || !set.has(obj) || !set.has(sym))
            throw Error("lost key");
        """
        with page("<body></body>",source,800) as realm:
            self.assertEqual(realm.errors,0)
            self.assertTrue(realm.command("document.title='ready'","s"))
