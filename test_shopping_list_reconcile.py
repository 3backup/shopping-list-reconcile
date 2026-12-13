import json
import unittest

from shopping_list_reconcile import baseline, plan


OPEN = [("Pineapple", False)]
CHECKED = [("Pineapple", True)]
TASK = [("a1", "pineapple")]
BOTH = baseline(OPEN, TASK)


class Shopping(unittest.TestCase):
    def test_existing_unrelated(self):
        rows = [("Apple", False)]
        old = baseline(rows, TASK)
        self.assertEqual(plan(old, rows, TASK, 100), (old, []))

    def test_same_item(self):
        self.assertEqual(plan({}, OPEN, TASK, 100), (BOTH, []))
        aliases = {" Maize ": "Corn"}
        state, edits = plan({}, [("MAIZE", False)], [("a1", "corn")], 100, aliases=aliases)
        self.assertEqual(state, {"corn": dict(open=1, checked=0, ids=["a1"])})
        self.assertFalse(edits)
        self.assertEqual(state, baseline([("Maize", False)], [("a1", "Corn")], aliases=aliases))

    def test_inferred_purchase_and_undo(self):
        a, edits = plan(BOTH, OPEN, [], 100, infer_completed=True)
        self.assertFalse(edits)
        self.assertFalse(plan(a, OPEN, [], 144, infer_completed=True)[1])
        self.assertEqual(plan(a, OPEN, TASK, 160), (BOTH, []))
        b, edits = plan(a, OPEN, [], 145, infer_completed=True)
        self.assertEqual(edits, [dict(kind="toggle", name="Pineapple", checked=True)])
        c, edits = plan(b, CHECKED, [], 160)
        self.assertFalse(edits)
        self.assertEqual(plan(c, CHECKED, TASK, 220)[1],
                         [dict(kind="toggle", name="Pineapple", checked=False)])

    def test_purchase_in_checklist(self):
        a, edits = plan(BOTH, CHECKED, TASK, 100)
        cmd = a["pineapple"]["queue"]
        self.assertEqual(cmd["target"], "a1")
        self.assertEqual(cmd["title"], "pineapple")
        self.assertFalse(edits)
        self.assertEqual(plan(a, CHECKED, TASK, 160), (a, []))
        cmd["ack"] = 170
        b, edits = plan(a, CHECKED, [], 220)
        self.assertNotIn("queue", b["pineapple"])
        self.assertIsNone(plan(b, OPEN, [], 220)[0]["pineapple"]["queue"]["target"])

    def test_no_close_on_disappearance_replacement_or_duplicates(self):
        for rows, tasks in [([], TASK), (CHECKED, [("b", "pineapple")]),
                            (CHECKED, TASK + [("b", "pineapple")])]:
            self.assertNotIn("queue", plan(BOTH, rows, tasks, 100)[0]["pineapple"])

    def test_added_task(self):
        a, edits = plan({}, [], TASK, 100)
        self.assertEqual(edits, [dict(kind="add", name="pineapple")])
        self.assertEqual(plan(a, [], TASK, 145), (a, edits))
        self.assertEqual(plan(a, OPEN, TASK, 145), (BOTH, []))

    def test_added_and_checked_during_delivery(self):
        a, _ = plan({}, OPEN, [], 100)
        cmd = a["pineapple"]["queue"]
        self.assertIsNone(cmd["target"])
        visible, _ = plan(a, OPEN, TASK, 110)
        b, _ = plan(visible, CHECKED, TASK, 120)
        self.assertNotIn("queue", b["pineapple"])
        self.assertEqual(cmd["uid"], b["pineapple"]["held"]["uid"])
        self.assertTrue(b["pineapple"]["held"]["bought"])
        b["pineapple"]["held"]["ack"] = 180
        self.assertNotIn("ack", cmd)
        self.assertEqual(plan(b, CHECKED, TASK, 220)[0]["pineapple"]["queue"]["target"], "a1")

    def test_close_retries_require_same_task_and_purchase(self):
        state, _ = plan(BOTH, CHECKED, TASK, 1)
        for rows, tasks in [
            (CHECKED, []),
            (CHECKED, [("b", "pineapple")]),
            (CHECKED, [("a1", "Pineapple")]),
            (CHECKED, [("a1", "Rice")]),
            (CHECKED, TASK + [("b", "pineapple")]),
            (OPEN, TASK),
            (OPEN + CHECKED, TASK),
            ([], TASK),
        ]:
            with self.subTest(rows=rows, tasks=tasks):
                result, _ = plan(state, rows, tasks, 2)
                self.assertTrue(result["pineapple"]["conflict"])
                self.assertNotIn("queue", result["pineapple"])

    def test_purchase_before_first_task_sighting(self):
        for acknowledged in (True, False):
            state, _ = plan({}, OPEN, [], 1)
            if acknowledged:
                state["pineapple"]["queue"]["ack"] = 2
            for now, tasks in [(3, []), (4, TASK), (150, TASK)]:
                state, edits = plan(state, CHECKED, tasks, now)
                self.assertFalse(edits)
                self.assertTrue(state["pineapple"]["bought"])
                self.assertTrue(state["pineapple"]["conflict"])
                self.assertNotIn("queue", state["pineapple"])

    def test_create_never_closes_replacement(self):
        state, _ = plan({}, OPEN, [], 1)
        seen, _ = plan(state, OPEN, TASK, 2)
        self.assertNotIn("queue", seen["pineapple"])
        self.assertEqual(seen["pineapple"]["held"]["seen"], "a1")
        for replacements in [[("b", "pineapple")], [("a1", "PINEAPPLE")],
                             TASK + [("b", "pineapple")]]:
            for acknowledged in (True, False):
                current = json.loads(json.dumps(seen))
                if acknowledged:
                    current["pineapple"]["held"]["ack"] = 3
                result, edits = plan(current, CHECKED, replacements, 4)
                self.assertFalse(edits)
                self.assertTrue(result["pineapple"]["conflict"])
                self.assertNotIn("queue", result["pineapple"])

    def test_create_retries_pause_when_item_is_gone_or_task_seen(self):
        state, _ = plan({}, OPEN, [], 1)
        for rows, tasks in [([], []), (OPEN, TASK), ([], TASK)]:
            result, _ = plan(state, rows, tasks, 2)
            self.assertNotIn("queue", result["pineapple"])
            self.assertIn("held", result["pineapple"])
        later, _ = plan(result, OPEN, [], 3)
        self.assertNotIn("queue", later["pineapple"])
        self.assertEqual(later["pineapple"]["held"]["seen"], "a1")

    def test_create_requires_one_unambiguous_open_row(self):
        state, _ = plan({}, OPEN + OPEN, [], 1)
        self.assertNotIn("queue", state["pineapple"])
        self.assertTrue(state["pineapple"]["conflict"])

    def test_lost_confirmation(self):
        a, _ = plan({}, OPEN, [], 100)
        visible, _ = plan(a, OPEN, TASK, 120)
        a["pineapple"]["queue"]["ack"] = 155
        self.assertFalse(plan(a, OPEN, [], 160)[1])
        self.assertEqual(plan(a, OPEN, TASK, 220), (BOTH, []))
        self.assertFalse(plan(a, OPEN, [], 280, infer_completed=True)[1])
        visible["pineapple"]["held"]["ack"] = 155
        self.assertFalse(plan(visible, OPEN, [], 280)[1])
        self.assertTrue(plan(visible, OPEN, [], 280, infer_completed=True)[1][0]["checked"])

    def test_partial_render(self):
        prev = baseline(OPEN, [])
        partial, _ = plan(prev, [], [], 100)
        self.assertEqual(plan(partial, OPEN, [], 100), (prev, []))
        prev = baseline(CHECKED, TASK)
        self.assertEqual(plan(prev, CHECKED, TASK, 160), (prev, []))

    def test_ack_without_observed_insertion(self):
        a, _ = plan({}, OPEN, [], 100)
        cmd = a["pineapple"]["queue"]
        cmd["ack"] = 155
        b, _ = plan(a, OPEN, [], 280)
        self.assertTrue(b["pineapple"]["conflict"])
        c, _ = plan(b, CHECKED, [], 340)
        self.assertNotIn("queue", c["pineapple"])
        paused, _ = plan(c, OPEN, [], 400)
        self.assertTrue(paused["pineapple"]["conflict"])
        self.assertNotIn("queue", paused["pineapple"])
        d, _ = plan(baseline(CHECKED, []), OPEN, [], 410)
        self.assertNotEqual(d["pineapple"]["queue"]["uid"], cmd["uid"])

    def test_conflict_does_not_wait_forever(self):
        a, _ = plan(BOTH, CHECKED, TASK, 100)
        a["pineapple"]["queue"]["ack"] = 105
        b, _ = plan(a, CHECKED, [("a1", "PINEAPPLE")], 160)
        self.assertNotIn("queue", b["pineapple"])
        self.assertTrue(plan(b, CHECKED, TASK, 220)[1])

    def test_reject_broken(self):
        for rows, tasks in [([("a", None)], TASK), (OPEN, TASK * 2),
                            (OPEN, [("", "missing")]), (OPEN, [(None, "missing")])]:
            with self.assertRaises(ValueError):
                plan(BOTH, rows, tasks, 100)

    def test_missing_task_may_have_moved(self):
        state = BOTH
        for now in (100, 145, 200, 10000):
            state, edits = plan(state, OPEN, [], now)
            self.assertEqual(state["pineapple"]["missing"], 100)
            self.assertFalse(edits)
        self.assertEqual(plan(state, OPEN, TASK, 10100), (BOTH, []))
        with self.assertRaises(ValueError):
            plan(state, OPEN, [], 10100, infer_completed="false")

    def test_no_implicit_translations(self):
        state = baseline([("Milk", False)], [("b", "mleko")])
        self.assertEqual(set(state), {"milk", "mleko"})

    def test_validate_aliases(self):
        for aliases in ({"a": "b", "b": "c"}, {"a": "b", "A": "c"}, {"": "b"}):
            with self.assertRaises(ValueError):
                baseline([], [], aliases=aliases)

    def test_import_policies(self):
        rows = [("Apple", False)]
        for policy in ("tasks", "all"):
            start = baseline(rows, TASK, policy=policy)
            state, edits = plan(start, rows, TASK, 100)
            self.assertEqual(edits, [dict(kind="add", name="pineapple")])
            self.assertEqual("queue" in state["apple"], policy == "all")
        with self.assertRaises(ValueError):
            baseline([], [], policy="unknown")

    def test_retry_after_json_round_trip(self):
        state, _ = plan({}, OPEN, [], 100)
        restored = json.loads(json.dumps(state))
        self.assertEqual(plan(restored, OPEN, [], 110), (state, []))


if __name__ == "__main__":
    unittest.main()
