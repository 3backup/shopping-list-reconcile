"""Run a synthetic shopping trip in memory."""

from shopping_list_reconcile import baseline, plan


def main():
    aliases = {"scallions": "spring onions"}
    rows = [("Scallions", False)]
    tasks = [("t1", "Spring onions")]
    state = baseline(rows, tasks, aliases=aliases)

    tasks.append(("t2", "Rice"))
    state, edits = plan(state, rows, tasks, 100, aliases=aliases)
    print("New task. Proposed checklist edits:", edits)

    # Simulate the edited checklist and a task moved to a different list.
    rows.append(("Rice", False))
    tasks.pop(0)
    state, _ = plan(state, rows, tasks, 110, aliases=aliases)
    state, edits = plan(state, rows, tasks, 200, aliases=aliases)
    print("Missing since:", state["spring onions"]["missing"], "Checklist edits:", edits)

    rows[1] = ("Rice", True)
    state, _ = plan(state, rows, tasks, 210, aliases=aliases)
    print("Checked Rice. Proposed task closure:", state["rice"]["queue"]["target"])


if __name__ == "__main__":
    main()
