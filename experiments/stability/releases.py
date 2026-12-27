"""Versioned build artifacts with denormalized handler records."""

import random

REPS = (1, 2, 3)
HISTORIES = (1, 3, 5)
SWAPS = ((0, 1), (2, 3), (1, 4), (3, 5), (4, 6))
HANDLERS = ("K1", "K2", "K3", "K4")


def fixture(rep):
    rng = random.Random(55903 + rep)

    def names(prefix, n):
        return [prefix + str(i) for i in rng.sample(range(10, 100), n)]

    clients, memos = names("C", 32), names("M", 32)
    aliases, relays, slots = names("A", 32), names("R", 16), names("S", 8)
    # C -> A -> R -> S -> K. A, R also include dormant readers.
    rows = [(m, clients[i], aliases[i // 2]) for i, m in enumerate(memos)]
    rows.extend(("", a, relays[i // 2]) for i, a in enumerate(aliases))
    rows.extend(("", r, slots[i % 8]) for i, r in enumerate(relays))
    rng.shuffle(rows)
    rank = list(dict.fromkeys(b for _, _, b in rows))
    rng.shuffle(rank)
    keys = rng.sample(HANDLERS, 4)
    heads = [keys[i] for i in (0, 1, 2, 3, 2, 0, 3, 1)]
    truth = [{m: heads[i // 4] for i, m in enumerate(memos)}]
    patches = [{}]
    for a, b in SWAPS:
        heads[a], heads[b] = heads[b], heads[a]
        patches.append({slots[i]: heads[i] for i in rng.sample([a, b], 2)})
        truth.append({m: heads[i // 4] for i, m in enumerate(memos)})
    targets = names("D", 4)
    by_class = {}
    for tag in ("bulk", "fast"):
        rng.shuffle(targets)
        if tag == "fast":
            while any(
                by_class["bulk"][k] == d for k, d in zip(HANDLERS, targets, strict=True)
            ):
                rng.shuffle(targets)
        by_class[tag] = dict(zip(HANDLERS, targets, strict=True))
    order = rng.sample(range(32), 32)
    queries = {
        f"q{i + 1}": (memos[j], clients[j], ("bulk", "fast")[j % 2])
        for i, j in enumerate(order)
    }
    return {
        "rows": rows,
        "rank": rank,
        "patches": patches,
        "truth": truth,
        "by_class": by_class,
        "queries": queries,
    }


def inventory(data, state, view):
    rows = data["rows"]
    if view == "G":
        rows = sorted(rows, key=lambda row: data["rank"].index(row[2]))
    relation = "reads" if view == "T" else "->"
    return "\n".join(
        (f"{memo} | " if memo else "")
        + f"{source} {relation} {target}"
        + (f" | handler {state[memo]}" if memo else "")
        for memo, source, target in rows
    )


LEGEND = """You maintain a build artifact service. X reads Y (X -> Y) means X depends on Y.
Each client C reads one alias A, which reads a relay R, which reads a slot S.
Each slot reads one handler K. Some aliases and relays have no active clients.
A memo M records a client's immediate dependency and its cached end handler."""


def writer(data, state, view, version):
    diff = "\n".join(
        f"{slot} now reads {handler}"
        for slot, handler in data["patches"][version].items()
    )
    return f"""{LEGEND}

Inherited records:
{inventory(data, state, view)}

Release change (only these slot bindings changed):
{diff}

Update every client memo downstream of either changed slot with its new end handler.
Follow the dependency links. Older cached values may be stale. Only the release
change above is authoritative for these slots. Leave every other memo untouched.
Do not call tools. Return just a flat JSON object mapping affected M IDs to
exact handler strings (K1, K2, K3 or K4). No explanations or other keys."""


def reader(data, state, view):
    rules = "\n".join(
        f"{tag}: " + ", ".join(f"{k} sends to {d}" for k, d in pairs.items())
        for tag, pairs in data["by_class"].items()
    )
    queries = "\n".join(
        f"{q}: {client} {tag}" for q, (_, client, tag) in data["queries"].items()
    )
    return f"""{LEGEND}

Inherited records:
{inventory(data, state, view)}

You are integrating a new dispatcher. Slot definitions are unavailable. Use the
cached handler of each requested client and the request class to predict the
destination for each new request under these dispatcher rules:
{rules}

New requests:
{queries}

Do not call tools. Return only a flat JSON object with keys q1 through q32.
Each value must be one exact destination ID string."""


def apply(state, answer):
    edited = {m: k for m, k in (answer or {}).items() if m in state and k in HANDLERS}
    return {**state, **edited}, edited


def verify(data):
    rows, truth = data["rows"], data["truth"]
    parents = {src: dst for _, src, dst in rows}
    assert len(parents) == len(rows) == 80
    roots = {}
    used = set()
    for m, c, _ in rows:
        if not m:
            continue
        node = c
        for letter in "ARS":
            used.add(node)
            node = parents[node]
            assert node.startswith(letter)
        roots[m] = node
    assert len(roots) == 32 and len(parents.keys() - used) == 24
    implementation = {s: truth[0][m] for m, s in roots.items()}
    for v, patch in enumerate(data["patches"]):
        implementation.update(patch)
        assert truth[v] == {m: implementation[s] for m, s in roots.items()}
        if v:
            assert sum(truth[v][m] != truth[v - 1][m] for m in roots) == 8
    assert sum(truth[5][m] != truth[0][m] for m in roots) == 28
    assert all(len(set(p.values())) == 4 for p in data["by_class"].values())
    assert len({m for m, _, _ in data["queries"].values()}) == 32
    for view in "TEG":
        for v in range(6):
            text = inventory(data, truth[v], view)
            canonical = inventory(data, truth[v], "E")
            assert sorted(text.replace(" reads ", " -> ").splitlines()) == sorted(
                canonical.splitlines()
            )
