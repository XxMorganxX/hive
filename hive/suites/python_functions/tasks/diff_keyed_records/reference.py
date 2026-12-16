from itertools import combinations


def diff_keyed_records(old: list[dict], new: list[dict]) -> list[list]:
    """Diff two record lists matched by "id": removed, added (with position), moved, then changed fields."""
    old_by_id = {record["id"]: record for record in old}
    new_by_id = {record["id"]: record for record in new}
    common_new = [record["id"] for record in new if record["id"] in old_by_id]
    common_old = [record["id"] for record in old if record["id"] in new_by_id]
    shift = {identifier: abs(common_old.index(identifier) - common_new.index(identifier)) for identifier in common_new}
    moved = set()
    for size in range(len(common_new), -1, -1):
        candidates = []
        for kept in combinations(common_new, size):
            if list(kept) == [identifier for identifier in common_old if identifier in kept]:
                moved_ids = sorted(set(common_new) - set(kept))
                candidates.append((sum(shift[identifier] for identifier in moved_ids), moved_ids))
        if candidates:
            moved = set(min(candidates)[1])
            break
    result = [["removed", record["id"]] for record in old if record["id"] not in new_by_id]
    result += [["added", record["id"], index] for index, record in enumerate(new) if record["id"] not in old_by_id]
    result += [["moved", identifier] for identifier in common_new if identifier in moved]
    for identifier in common_new:
        before, after = old_by_id[identifier], new_by_id[identifier]
        for field in sorted((set(before) | set(after)) - {"id"}):
            if before.get(field) != after.get(field):
                result.append(["changed", identifier, field, before.get(field), after.get(field)])
    return result
