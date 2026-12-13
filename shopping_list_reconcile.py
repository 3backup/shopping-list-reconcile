"""Plan shopping list changes from complete checklist and open-task snapshots."""

from collections import defaultdict
import re
import uuid


def _key(title):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("expected a nonempty title")
    return title.strip().casefold()


def _aliases(aliases):
    table = {}
    for source, target in (aliases or {}).items():
        source, target = _key(source), _key(target)
        if table.setdefault(source, target) != target:
            raise ValueError("conflicting aliases")
    if any(table.get(target, target) != target for target in table.values()):
        raise ValueError("map aliases directly to canonical names")
    return table


def _group(rows, tasks, aliases):
    table = _aliases(aliases)

    def canonical(title):
        key = _key(title)
        return table.get(key, key)

    groups = defaultdict(lambda: ([], [], {}))
    for title, checked in rows:
        if type(checked) is not bool:
            raise ValueError("expected a boolean checklist flag")
        groups[canonical(title)][int(checked)].append(title)
    ids = set()
    for uid, title in tasks:
        if not isinstance(uid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", uid) or uid in ids:
            raise ValueError("invalid or duplicate task ID")
        ids.add(uid)
        groups[canonical(title)][2][uid] = title
    return groups


def baseline(rows, tasks, policy="new", *, aliases=None):
    """Select which existing items to import on the first plan."""
    if policy not in ("new", "tasks", "all"):
        raise ValueError("expected new, tasks or all")
    result = {}
    for name, (active, checked, todo) in _group(rows, tasks, aliases).items():
        result[name] = dict(open=len(active) if policy != "all" else 0,
                            checked=len(checked), ids=sorted(todo) if policy == "new" else [])
    return result


def _queue(title, at, target=None):
    return dict(uid=str(uuid.uuid4()), title=title, created=at, target=target)


def _creation(rec, command, active, checked, todo, bought, at):
    """Reconcile a pending creation. Only a verified ID can become a close."""
    ids = rec["ids"]
    seen = command.get("seen")
    purchased = bought or command.get("bought", False)
    changed = seen and ids and (ids != [seen] or todo[seen] != command.get("seen_title"))
    if len(ids) > 1 or changed:
        rec["conflict"] = True
        if purchased:
            rec["bought"] = True
        return
    if purchased and (not seen or not checked or active or not ids):
        # A late task could be an unrelated addition with the same name.
        rec.update(conflict=True, bought=True)
        return

    if "ack" not in command or at < command["ack"]:
        pending = dict(command)
        if ids:
            pending.update(seen=ids[0], seen_title=todo[ids[0]])
        if purchased:
            pending["bought"] = True
        if pending.get("seen") or not active or purchased:
            rec["held"] = pending
        elif active == [command["title"]]:
            rec["queue"] = pending
        else:
            rec["conflict"] = True
        return

    if ids:
        if purchased:
            rec["queue"] = _queue(todo[seen], at, seen)
        elif not active:
            rec["conflict"] = True
    elif at - command["ack"] < 90:
        rec["held"] = dict(command)
    elif not seen:
        rec["conflict"] = True
    elif active:
        rec["missing"] = command["ack"]


def plan(old, rows, tasks, at, *, aliases=None, infer_completed=False):
    """Return (next_state, checklist_edits). Task commands live in next_state."""
    if type(infer_completed) is not bool:
        raise ValueError("infer_completed must be a boolean")
    new, edits = {}, []
    groups = _group(rows, tasks, aliases)
    for name in sorted(groups.keys() | old.keys()):
        active, checked, todo = groups[name]
        prev = old.get(name, {})
        before = prev.get("open", 0)
        bought = len(checked) > prev.get("checked", 0)
        ids = sorted(todo)
        last_ids = prev.get("ids", [])
        rec = dict(open=len(active), checked=len(checked), ids=ids)
        new[name] = rec
        if prev.get("conflict"):
            # Only the caller can decide which side of a conflict to trust.
            rec["conflict"] = True
            if prev.get("bought") or bought:
                rec["bought"] = True
            continue
        pending = prev.get("queue") or prev.get("held")
        if before and not active and not bought and not pending:
            # Give a temporarily missing checklist row one minute to return.
            since = prev.get("lost", at)
            if at - since < 60:
                new[name] = dict(prev, lost=since)
                continue
        want = prev.get("desired_open")
        missing = prev.get("missing")

        if pending:
            target = pending["target"]
            if target is None:
                _creation(rec, pending, active, checked, todo, bought, at)
                if "missing" not in rec:
                    continue
                missing = rec["missing"]
            elif "ack" not in pending:
                if (ids == [target] and todo[target] == pending["title"]
                        and checked and not active):
                    rec["queue"] = dict(pending)
                else:
                    rec["conflict"] = True
                continue
            else:
                if target in ids:
                    if at - pending["ack"] < 120 and todo[target] == pending["title"]:
                        rec["held"] = dict(pending)
                    elif not active:
                        rec["desired_open"] = True
                    continue
                # Preserve a re-add while the previous task was closing.
                last_ids, before = [], 0

        if ids and active:
            continue
        if ids:
            unique = len(ids) == 1 and ids == last_ids
            if before and bought and unique and want is None:
                rec["queue"] = _queue(todo[ids[0]], at, ids[0])
            elif want is True or set(ids) - set(last_ids):
                title = todo[ids[0]].strip()
                rec["desired_open"] = True
                if checked:
                    edits.append(dict(kind="toggle", name=checked[0], checked=False))
                elif len(title) <= 500 and not re.search(r"[\r\n\x00]", title):
                    edits.append(dict(kind="add", name=title))
            continue
        if active:
            if len(active) > before and want is not True:
                if len(active) == 1:
                    rec["queue"] = _queue(active[0], at)
                else:
                    rec["conflict"] = True
            elif missing is not None or (last_ids and before):
                # Deletion, moving and completion all look alike in an open-task list.
                since = at if missing is None else missing
                rec["missing"] = since
                if infer_completed and at - since >= 45:
                    edits.append(dict(kind="toggle", name=active[0], checked=True))
            continue
        if not checked:
            del new[name]
    return new, edits
