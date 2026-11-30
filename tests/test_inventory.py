
import csv
import io
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from inventory import Inventory, Problem, STATIONS, grams


class InventoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.now = 1_800_000_000_000
        self.db = Inventory(self.path, lambda: self.now)

    def station(self, device="FT-01"):
        return next(s for s in self.db.dashboard()["stations"] if s["device_id"] == device)

    def reading(self, weight, status="valid", device="FT-01", ingredient="FLOUR"):
        self.now += 1
        return self.db.record_reading({"device_id": device, "ingredient_id": ingredient,
                                      "net_kg": weight, "status": status, "at": self.now})

    def entry(self, kind, amount, key="one", reason="Spill", device="FT-01"):
        return self.db.log({"kind": kind, "quantity_kg": amount, "request_id": key, "reason": reason,
                            "device_id": device}, "staff")

    def decision(self, view, choice="acknowledged"):
        return self.db.decide({"device_id": view["device_id"], "basis_at": view["last_valid_at"],
                               "target_kg": view["target_kg"], "choice": choice}, "manager")

    def test_five_devices_match_ingredients_and_seed_statuses(self):
        views = self.db.dashboard()["stations"]
        self.assertEqual([(s["device_id"], s["ingredient_id"]) for s in views], [s[:2] for s in STATIONS])
        self.assertEqual([s["state"] for s in views], ["normal", "low", "stale", "normal", "normal"])
        self.assertTrue(all(s["last_valid_at"] and s["reading_status"] == "valid" for s in views))

    def test_mass_validation_and_gram_precision(self):
        for value in (None, True, [], {}, "", -0.001, 10.001, 0.0005, "NaN", "Infinity", "unavailable"):
            with self.subTest(value=value), self.assertRaises(Problem):
                grams(value, "net weight")
        for value, expected in ((0,0), (0.001,1), ("1.235",1235), ("10",10000)):
            self.assertEqual(grams(value, "net weight"), expected)

    def test_wrong_device_mapping_time_status_and_invalid_payload(self):
        base = {"device_id":"FT-01","ingredient_id":"FLOUR","net_kg":1,"status":"valid"}
        for changes in ({"ingredient_id":"RICE"}, {"device_id":"FT-X"}, {"status":"faulty"},
                        {"at":self.now+100}, {"at":False}, {"status":"invalid"}):
            with self.subTest(changes=changes), self.assertRaises(Problem):
                self.db.record_reading({**base, **changes})
        self.assertEqual(self.station()["net_kg"],4.2)

    def test_twenty_two_reading_alert_scenarios_and_recovery(self):
        for i in range(20):
            with self.subTest(i=i):
                self.reading(1.5)
                self.assertEqual(self.station()["state"],"normal")
                self.reading((10 + i)/100)
                self.assertEqual(self.station()["state"],"pending")
                self.reading(0.2)
                self.assertEqual(self.station()["state"],"low")
                self.reading(2)
                self.assertEqual(self.station()["low_count"],0)

    def test_invalid_breaks_streak_and_preserves_last_valid_weight(self):
        self.reading(1)
        self.reading(None, "invalid")
        s = self.station()
        self.assertEqual((s["net_kg"],s["state"],s["recommended_kg"]), (1,"invalid",None))
        self.reading(.5)
        self.assertEqual(self.station()["state"],"pending")

    def test_at_120_seconds_stale_holds_recommendation_until_fresh(self):
        self.reading(.5)
        self.now += 119_999
        self.assertFalse(self.station()["stale"])
        self.now += 1
        self.assertEqual((self.station()["state"],self.station()["recommended_kg"]), ("stale",None))
        self.reading(.4)
        self.assertEqual(self.station()["state"],"pending")
        self.assertEqual(self.station()["recommended_kg"],5.6)

    def test_replayed_samples_are_idempotent_and_out_of_order_rejected(self):
        result = self.reading(1.0)
        row = {"device_id":"FT-01","ingredient_id":"FLOUR","status":"valid","net_kg":1,"at":result["at"]}
        self.assertTrue(self.db.record_reading(row)["duplicate"])
        self.assertEqual(self.station()["low_count"],1)
        for changed in ({**row,"net_kg":.1},{**row,"at":result["at"]-1}):
            with self.assertRaises(Problem) as exc: self.db.record_reading(changed)
            self.assertEqual(exc.exception.status,409)

    def test_threshold_changes_require_new_confirmation(self):
        self.db.settings({"device_id":"FT-01","threshold_kg":5,"target_kg":8})
        self.assertEqual(self.station()["state"],"awaiting")
        self.reading(4); self.assertEqual(self.station()["state"],"pending")
        self.reading(3); self.assertEqual(self.station()["state"],"low")
        with self.assertRaises(Problem): self.db.settings({"device_id":"FT-01","threshold_kg":9,"target_kg":8})

    def test_ten_reorder_pairs(self):
        pairs = [(6,0), (6,.1), (6,2.345), (6,6), (6,9), (9.8,9.7), (3,1.2), (8,9), (2,2), (1,0)]
        for target, weight in pairs:
            with self.subTest(target=target, weight=weight):
                self.db.settings({"device_id":"FT-01","threshold_kg":0,"target_kg":target})
                self.reading(weight)
                self.assertAlmostEqual(self.station()["recommended_kg"],max(0,target-weight))

    def test_manager_review_persistence_and_changed_or_stale_basis(self):
        s = self.station()
        for choice in ("acknowledged","dismissed"):
            self.decision(s,choice)
            self.assertEqual(self.station()["decision"]["choice"],choice)
        self.db = Inventory(self.path, lambda: self.now)
        self.assertEqual(self.station()["decision"]["author"],"manager")
        self.reading(4)
        self.assertIsNone(self.station()["decision"])
        with self.assertRaises(Problem): self.decision(s)
        s=self.station()
        self.now += 120_000
        with self.assertRaises(Problem): self.decision(s)

    def test_target_change_clears_old_review_even_when_target_restored(self):
        self.decision(self.station())
        for value in (8,6):
            self.db.settings({"device_id":"FT-01","threshold_kg":1.5,"target_kg":value})
        self.assertIsNone(self.station()["decision"])

    def test_ten_entries_each_type_leave_measured_stock_unchanged(self):
        before = self.station()["net_kg"]
        for i in range(10):
            for kind, amount, reason in (("delivery",2,"Received"),("waste",.3,"Spill"),("correction",-.1,"Prior entry overstated")):
                self.entry(kind,amount,f"{kind}-{i}",reason)
        snapshot = self.db.dashboard()
        for kind in ("delivery","waste","correction"):
            rows = [r for r in snapshot["entries"] if r["kind"]==kind and r["author"]=="staff"]
            self.assertEqual(len(rows),10)
            self.assertTrue(all(r["at"]==self.now and r["reason"] for r in rows))
        self.assertEqual(self.station()["net_kg"],before)
        self.assertEqual(self.db.dashboard()["waste"][0]["weight_kg"],3.18)

    def test_entry_validation_duplicate_retries_and_rollback(self):
        for kind, amount, reason in (("waste",0,"Spill"),("waste",.1,"Unknown"),("delivery",-1,""),
                                     ("correction",0,"Counting error"),("correction",-.2,"")):
            with self.subTest(kind=kind,amount=amount), self.assertRaises(Problem):
                self.entry(kind,amount,reason=reason)
        self.assertFalse(self.entry("waste",.2)["duplicate"])
        self.assertTrue(self.entry("waste",.2)["duplicate"])
        with self.assertRaises(Problem): self.entry("waste",.3)
        self.assertEqual(len(self.db.dashboard()["entries"]),3)

    def test_five_waste_datasets_and_csv_reconcile(self):
        for i, (device, ingredient, *_) in enumerate(STATIONS,1):
            self.entry("waste",i/10,"w"+device,"Damage",device)
            self.entry("waste",.025,"x"+device,"Damage",device)
            self.entry("delivery",1,"d"+device,"",device)
        rows=list(csv.DictReader(io.StringIO(self.db.waste_csv())))
        self.assertEqual(list(rows[0]),["ingredient_id","ingredient","reason","entries","waste_kg"])
        for i, (_, ingredient, *_) in enumerate(STATIONS,1):
            row=next(r for r in rows if r["ingredient_id"]==ingredient and r["reason"]=="Damage")
            self.assertEqual((row["entries"], row["waste_kg"]), ("2",f"{i/10+.025:.3f}"))

    def test_restart_preserves_rows_and_does_not_duplicate_seed(self):
        self.reading(3); self.entry("waste",.4)
        snapshot=self.db.dashboard()
        self.db=Inventory(self.path,lambda:self.now)
        self.assertEqual(self.db.dashboard(),snapshot)

    def test_simultaneous_retries_record_one_event(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            results=list(pool.map(lambda _: self.entry("waste",.4), range(8)))
        self.assertEqual(sum(not r["duplicate"] for r in results),1)
        self.assertEqual(len(self.db.dashboard()["entries"]),3)
