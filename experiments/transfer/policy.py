"""Synthetic approval control. Swap approval pairs while freezing code and all scopes."""

import inspect
import re
from typing import NamedTuple


class Rule(NamedTuple):
    uid: str
    target: str
    channel: str
    excludes: str
    team: str
    ticket: str
    replaces: str = "NONE"


def layout(view, channel, origin):
    if view == "caption" and channel == "paper":
        view = "box"
    if channel == "preview":
        channel = "web"
    target = {"caption": "slot", "box": "rect", "stamp": "badge"}[view]
    return target, channel, origin


def publishing(intent, channel, origin):
    if intent == "preview" and origin == "retry":
        intent = "export"
    if intent == "export" and channel == "browser":
        channel = "cloud"
    target = {"preview": "latest", "export": "success", "audit": "history"}[intent]
    return target, channel, origin


# Row order intentionally differs from replacement order. Role names have no authority
# outside this simulation. Only the two specified active approval pairs are swapped.
SCENARIOS = (
    (
        layout,
        (
            Rule("R04", "rect", "ANY", "replay", "Mica", "AX18"),
            Rule("R08", "slot", "web", "batch", "Oriel", "BN24", "R06"),
            Rule("R02", "slot", "web", "replay", "Lumen", "BX19"),
            Rule("R09", "badge", "web", "batch", "Flint", "BN42"),
            Rule("R01", "slot", "ANY", "replay", "Vale", "AX81"),
            Rule("R05", "rect", "paper", "manual", "Sable", "BX91"),
            Rule("R06", "slot", "web", "manual", "Vesta", "BN41", "R02"),
            Rule("R03", "badge", "paper", "replay", "Kite", "BX18"),
            Rule("R07", "rect", "web", "batch", "Pine", "AX24"),
        ),
        ("R08", "R05"),
        (
            ("caption", "preview", "manual"),
            ("caption", "web", "batch"),
            ("box", "paper", "manual"),
            ("stamp", "preview", "batch"),
            ("caption", "paper", "batch"),
            ("caption", "web", "replay"),
            ("box", "preview", "batch"),
            ("box", "paper", "replay"),
        ),
    ),
    (
        publishing,
        (
            Rule("R03", "latest", "browser", "retry", "Reed", "LD52"),
            Rule("R09", "success", "cloud", "direct", "Opal", "KV12", "R07"),
            Rule("R05", "history", "cloud", "retry", "Delta", "KG12"),
            Rule("R01", "success", "ANY", "retry", "Grove", "LD25"),
            Rule("R07", "success", "ANY", "direct", "Ivory", "LD57", "R02"),
            Rule("R06", "latest", "cloud", "direct", "Finch", "KG21"),
            Rule("R04", "latest", "ANY", "mirror", "Gale", "KV21"),
            Rule("R08", "history", "browser", "mirror", "Hazel", "LD75"),
            Rule("R02", "success", "disk", "direct", "Spruce", "KV52"),
        ),
        ("R04", "R09"),
        (
            ("preview", "browser", "retry"),
            ("preview", "cloud", "direct"),
            ("export", "browser", "direct"),
            ("preview", "cloud", "mirror"),
            ("audit", "browser", "direct"),
            ("preview", "disk", "direct"),
            ("export", "disk", "retry"),
            ("export", "cloud", "mirror"),
        ),
    ),
)

TEXT = (
    "[{uid}] This rule governs {target} on channel {channel} except for origin {excludes}. "
    "Team {team} approves under ticket {ticket}. This rule replaces {replaces}."
)
GRAPH = (
    "[{uid}] governs -> {target} | channel -> {channel} | excludes -> {excludes} | "
    "team -> {team} | ticket -> {ticket} | replaces -> {replaces}"
)

HEADER = """Determine the required release approval for each independent Python call below.
The function returns (operation, channel, origin). Each line describes one rule identified
by its bracketed ID. Remove all rules named as replaced, even those replaced by a rule
that was later replaced itself. NONE means no predecessor. Line order has no priority.
Match the returned operation and channel. ANY matches all channels. Discard rules excluding
the returned origin before preferring an exact channel over ANY. No other rules apply.
Return only a flat JSON object with keys q1 through q8. Each value must be the exact
string "TeamName/TicketID" without spaces, or "unknown" if no active rule applies.
Preserve case. Use only the material below. Do not use tools."""


def decide(rules, result):
    target, channel, origin = result
    retired = {r.replaces for r in rules}
    eligible = [
        r
        for r in rules
        if r.uid not in retired
        and r.target == target
        and r.channel in (channel, "ANY")
        and r.excludes != origin
    ]
    winners = [r for r in eligible if r.channel == channel] or eligible
    if not winners:
        return "unknown"
    (winner,) = winners
    return f"{winner.team}/{winner.ticket}"


def exchange(rules, swap):
    a, b = (next(r for r in rules if r.uid == uid) for uid in swap)
    exchanges = {a.uid: b, b.uid: a}
    return tuple(
        r._replace(team=other.team, ticket=other.ticket)
        if (other := exchanges.get(r.uid))
        else r
        for r in rules
    )


def cases():
    out = []
    for route, rules, swap, calls in SCENARIOS:
        code = inspect.getsource(route).strip()
        queries = {f"q{i}": args for i, args in enumerate(calls, 1)}
        tests = "\n".join(
            f"{k} {route.__name__}{args!r}" for k, args in queries.items()
        )
        for inventory in (rules, exchange(rules, swap)):
            gold = {k: decide(inventory, route(*args)) for k, args in queries.items()}
            case = {"id": f"p{len(out) + 1}", "gold": gold}
            for name, template in (("text", TEXT), ("graph", GRAPH)):
                lines = "\n".join(template.format(**r._asdict()) for r in inventory)
                case[name] = f"{HEADER}\n\n{code}\n\n{lines}\n\n{tests}"
            out.append(case)
    return out


def verify():
    data = cases()
    for idx, (_, rules, swap, _) in enumerate(SCENARIOS):
        original, flipped = data[2 * idx : 2 * idx + 2]
        assert len({r.uid for r in rules}) == len(rules)
        assert exchange(exchange(rules, swap), swap) == rules
        assert (
            sum(original["gold"][k] != flipped["gold"][k] for k in original["gold"])
            == 4
        )
        for case, expected in [(original, rules), (flipped, exchange(rules, swap))]:
            # Parse both serialized views back to independent, ordered records.
            for name, template in (("text", TEXT), ("graph", GRAPH)):
                expr = re.escape(template)
                for key in Rule._fields:
                    expr = expr.replace(re.escape("{" + key + "}"), r"(\w+)")
                lines = case[name].split("\n\n")[-2].splitlines()
                assert (
                    tuple(Rule(*re.fullmatch(expr, line).groups()) for line in lines)
                    == expected
                )
            assert "unknown" in case["gold"].values()
        # Independently hand-audited winners, including precedence and supersession.
        winners = (
            ("R08", "R01", "R04", None, "R05", "R08", "R04", "R05"),
            ("R09", "R04", "R01", "R06", "R08", "R04", None, "R09"),
        )[idx]
        for case, inventory in [(original, rules), (flipped, exchange(rules, swap))]:
            pairs = {r.uid: f"{r.team}/{r.ticket}" for r in inventory}
            assert list(case["gold"].values()) == [
                pairs.get(uid, "unknown") for uid in winners
            ]
    return True


if __name__ == "__main__":
    verify()
