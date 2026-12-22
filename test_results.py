import unittest
import tempfile
from pathlib import Path
from openpyxl import load_workbook
from results import normalize, export, read_table


class ResultsTests(unittest.TestCase):
    def test_open_original_export_and_save_copy(self):
        row = normalize(
            {"Name": "Test card", "Copies": "5 [Basic 2, Glossy 2, Royal 1]", "Dustable": "4"}
        )
        self.assertEqual(
            [row[k] for k in ("normal", "glossy", "royal", "dustable")], ["2", "2", "1", "4"]
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "库存.csv"
            export(path, [row])
            self.assertEqual(read_table(path)[0]["total"], "5")

    def test_xlsx_handles_untrusted_names(self):
        row = normalize({"card_name": "=1+3", "normal": "3", "glossy": "0", "royal": "0"})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "库存.xlsx"
            export(path, [row])
            wb = load_workbook(path)
            self.assertEqual(wb.active["A2"].data_type, "s")
            self.assertEqual(wb.active["E2"].value, 3)
            wb.close()
