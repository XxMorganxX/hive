def first_fit_heap_allocator(heap_size: int, operations: list[str]) -> dict:
    """Simulate a first-fit heap allocator with 8-byte rounding, coalescing and realloc; return results and free blocks."""
    free = [[0, heap_size]]  # maximal free blocks [start, size], sorted by start
    live = {}  # name -> [start, size]

    def release(start, size):
        free.append([start, size])
        free.sort()
        merged = []
        for block in free:
            if merged and merged[-1][0] + merged[-1][1] == block[0]:
                merged[-1][1] += block[1]
            else:
                merged.append(block)
        free[:] = merged

    def first_fit(size):
        for block in free:
            if block[1] >= size:
                start = block[0]
                block[0] += size
                block[1] -= size
                if block[1] == 0:
                    free.remove(block)
                return start
        return -1

    results = []
    for operation in operations:
        verb, name, *rest = operation.split()
        size = (int(rest[0]) + 7) // 8 * 8 if rest else 0
        if verb == "free":
            if name in live:
                release(*live.pop(name))
            continue
        if verb == "alloc" or name not in live:
            start = first_fit(size)
            if start >= 0:
                live[name] = [start, size]
            results.append(start)
            continue
        start, old = live[name]
        if size <= old:
            if size < old:
                release(start + size, old - size)
            live[name] = [start, size]
            results.append(start)
            continue
        after = next((b for b in free if b[0] == start + old), None)
        if after is not None and after[1] >= size - old:
            after[0] += size - old
            after[1] -= size - old
            if after[1] == 0:
                free.remove(after)
            live[name] = [start, size]
            results.append(start)
            continue
        saved = [list(b) for b in free]
        release(start, old)
        new_start = first_fit(size)
        if new_start < 0:
            free[:] = saved
            results.append(-1)
        else:
            live[name] = [new_start, size]
            results.append(new_start)
    return {"results": results, "free": [list(b) for b in free]}
