import tempfile
import unittest
import csv
from pathlib import Path
from inventory import Inventory, counts, exact_three

class InventoryTests(unittest.TestCase):
    def test_count_parser(self):
        self.assertEqual(counts("0/1/2"),(0,1,2))
        self.assertEqual(counts("0 / 0 / 1"),(0,0,1))
        self.assertIsNone(counts("0/1"))
    def test_duplicate(self):
        i=Inventory()
        i.add("Dark Magician",(2,0,0),(0,0),123)
        i.add("dark  magician",(2,0,0),(0,0),123)
        i.add("Dark Magician",(2,0,0),(1,0),123)
        self.assertEqual(len(i.cards),1)
        self.assertEqual(len(i.cards["dark magician"]["variants"]),1)
        with tempfile.TemporaryDirectory() as d:
            i.export(d)
            with (Path(d)/"collection.csv").open(encoding="utf-8-sig") as f:
                r=next(csv.DictReader(f))
            self.assertEqual(r["estimated_total"],"2")
    def test_variant(self):
        i=Inventory()
        i.add("Blue-Eyes White Dragon",(1,0,0),(0,0),0)
        i.add("Blue-Eyes White Dragon",(0,0,1),(0,1),2**64-1)
        self.assertEqual(len(i.cards),1)
        self.assertEqual(len(i.cards["blue-eyes white dragon"]["variants"]),2)
    def test_end(self):
        a=("Dark Magician",(1,0,0),(3,5))
        b=("Dark Magician",(2,0,0),(3,5))
        self.assertFalse(exact_three([a,a,a],False))
        self.assertFalse(exact_three([a,a],True))
        self.assertFalse(exact_three([a,b,a],True))
        self.assertTrue(exact_three([a,a,a],True))
        self.assertFalse(exact_three([a,a,("Dark Magician",(1,0,0),(4,5))],True))

if __name__=="__main__":
    unittest.main()
