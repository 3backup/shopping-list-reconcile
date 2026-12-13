# Shopping list reconcile

A small Python module that compares a shopping checklist with a list of open
tasks. It proposes edits in either direction and keeps track of pending task
commands. The module uses the standard library and runs offline. It has no
service adapters, storage or scheduler.

Run the example and tests from the project directory with Python 3.9 or newer.

```sh
python3 demo.py
python3 -m unittest -v
```

## Plan a change

Copy `shopping_list_reconcile.py` into your project. Supply complete snapshots
of one checklist and one open-task list. Skip a cycle if either read fails.

```python
from shopping_list_reconcile import baseline, plan

rows = [("Pears", False)]  # title, checked
tasks = [("t1", "pears")]  # stable ID, title
state = baseline(rows, tasks)

tasks.append(("t2", "Rice"))
state, edits = plan(state, rows, tasks, at=100)
assert edits == [{"kind": "add", "name": "Rice"}]

rows = [("Pears", True), ("Rice", False)]
state, edits = plan(state, rows, tasks, at=110)
command = state["pears"]["queue"]
assert command["target"] == "t1"
```

Call `baseline` once. By default (`policy="new"`) it leaves existing unmatched
items alone. Use `policy="tasks"` to import open tasks into the checklist, or
`policy="all"` to also import unchecked rows into the task list. Pass the same
snapshots to the first `plan` call to obtain those initial changes.

Titles match after trimming whitespace and applying Unicode case folding.
For synonyms, pass the same `aliases={"scallions": "spring onions"}` to
`baseline` and every `plan` call. Map each alias directly to one canonical
name. Task IDs must be unique strings containing only ASCII letters, digits,
underscores and hyphens. Use nondecreasing timestamps in seconds for `at` and
acknowledgements, with the same clock across restarts.

## Apply a plan

1. Save the returned state before attempting changes. It is JSON compatible.
   Feed the latest state into the next call. Keep separate state per list pair.
2. Review checklist edits. An `add` supplies a name. A `toggle` supplies a
   name and the desired `checked` value. Edits may repeat until observed.
   Check the current row before applying a change.
3. Consider only `queue` entries from the latest plan without `ack`. Never
   send a `held` command or act on a product marked `conflict`. Verify both
   lists immediately before every send, including retries. For creation
   (`target=None`), confirm a single matching unchecked row and no matching
   task. For closure, confirm the sole matching open task still has the
   exact ID and title, the row is checked and no matching row is open.
   If anything changed, take fresh snapshots and replan.
4. Reuse `uid` as an idempotency key. After successful delivery, set
   `command["ack"]` to the acknowledgement time and save the updated state.
   Match late receipts by `uid`, including commands now under `held`. Never
   resend an acknowledged command. A closure can wait up to 120 seconds for
   the task to disappear before the planner tries to restore the checklist row.

## Pauses and conflicts

The planner holds a pending creation when a task appears or the unchecked
row disappears. An observed task ID stays attached to the held command.
A subsequent purchase can close that task only after acknowledgement and
verification of the same ID and title. A purchase before the first sighting
leaves a conflict with `bought=True`. A late task cannot undo the purchase.
An acknowledged creation still unseen after 90 seconds also causes a conflict.

Conflicts pause planning for that product across calls. Check the original
operation's status, resolve the two lists manually and take fresh snapshots.
Use `baseline(rows, tasks, aliases=aliases)` with the original alias mapping
to replace just the affected product's record in your state. Remove that
record if absent from the fresh baseline. Preserve unrelated pending work.

## Missing tasks and limits

A task may have been completed, deleted or moved. By default the planner
records `missing` in the product state and leaves the checklist row open.
Check the row yourself once you confirm the purchase. A returning task clears
the marker.

To opt into a time-based guess, pass `infer_completed=True` to `plan`.
An ordinary disappearance can then check a row after 45 seconds of absence.
For a previously observed creation still awaiting reconciliation, the planner
uses a 90-second grace period from acknowledgement. Both cases can mistake
a move for a purchase. Leave inference off if that matters.

The planner groups by product name. It cannot track quantities, distinguish
identically named items, recognize a rename as the same product, or resolve
all simultaneous edits. A missing checklist row gets a 60-second grace period.
The caller is responsible for validation against live data, durable storage,
retry safety and handling ambiguous matches. Use synthetic data in tests.

## License

[MIT](LICENSE)
