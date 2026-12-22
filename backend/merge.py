"""Three-way merge by paragraph ID: the common start, my copy and the saved copy."""

def merge(base, mine, theirs):
    B, M, T = ({x["id"]: x for x in blocks} for blocks in (base, mine, theirs))
    keep, conflicts = {}, []
    for i in {**T, **M, **B}:
        b, m, t = B.get(i), M.get(i), T.get(i)
        if m == t or m == b:
            keep[i] = t          # only they changed it (or both did the same)
        elif t == b:
            keep[i] = m          # only I changed it
        else:
            keep[i] = t or m     # both changed it: a person must choose
            conflicts.append({"id": i, "mine": m, "theirs": t})
    common = B.keys() & M.keys() & T.keys()
    order = lambda blocks: [x["id"] for x in blocks if x["id"] in common]
    first, second = theirs, mine
    if order(mine) != order(base):
        if order(theirs) in (order(base), order(mine)):
            first, second = mine, theirs
        else:
            conflicts.append({"id": "order", "mine": None, "theirs": None})
    ids = [x["id"] for x in first if keep.get(x["id"])]
    previous = None
    for x in second:             # slot in paragraphs that only the other copy has
        i = x["id"]
        if keep.get(i) and i not in ids:
            ids.insert(ids.index(previous) + 1 if previous in ids else 0, i)
        previous = i
    return [keep[i] for i in ids], conflicts
