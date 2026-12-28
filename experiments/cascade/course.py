"""One stream of handoffs. Each yield creates a new isolated Codex conversation."""

import random
import re

from network import loc, warnings

SEED = 421253
ARMS = "ABCDLGP"
REPS = [1, 2, 3]
UNKNOWN = {"choice": "UNKNOWN", "ref": None}
CHECKED = "LGP"


def questions(p, t, rep, reading):
    rs = p.recs.copy()
    random.Random(f"{SEED}-{p.name}-{t}-{rep}-{reading}").shuffle(rs)
    return [
        (
            r["id"],
            f"Q{i}" if reading else r["id"],
            r["reader_claim" if reading else "claim"],
        )
        for i, r in enumerate(rs, 1)
    ]


def task(p, t, rep, arm, phase, state, *, draft=None, failed=None):
    reading = phase in ("read", "before", "export")
    mode = "D" if phase == "export" else arm
    materials = p.materials(t if reading else t - 1, mode, state)
    hints = []
    if mode in "CLG":
        hints.append(
            "Optional Tekelili graph: tkll find [word], tkll show R1, tkll expand R1 --depth 6, tkll status. Use only these graph commands to read it, never its history or raw files."
        )
    if "handoff.md" in materials:
        hints.append(
            "You may open or search handoff.md"
            + (" (a synchronized export of this graph)." if mode in "LG" else ".")
        )
    if mode != "A":
        hints.append(
            (
                "Records are current estimates."
                if reading
                else "Records describe the previous release."
            )
            + " They may contain mistakes. UNKNOWN is unresolved."
        )
    if not reading and mode in CHECKED:
        hints.append(warnings(p.versions[t - 1], p.graphs[t - 1].report, mode != "L"))
    qa = questions(p, t, rep, reading)
    if reading:
        instr = "Predict the results of these new client requests on the CURRENT implementation."
        output = "Return one flat JSON object. Values must be just the option letter A, B, C or D for each Q key."
    else:
        instr = "Maintain the release handoff. Give the CURRENT outcome of every case and a decisive current source location."
        output = 'Return one flat JSON object. For each requested R key supply a string "LETTER|relative/path:line" with a single A, B, C or D option letter and a 1-based current source line. Use ? in place of a missing location.'
        if draft is not None:
            lines = [
                f"{rid} {draft[rid]['choice']} {loc(draft[rid]['ref'])}"
                for rid, _, _ in qa
            ]
            hints.append("Draft for this release:\n" + "\n".join(lines))
            if phase == "fix":
                qa = [q for q in qa if q[0] in failed]
                hints.append(
                    "The following checks failed on that draft. Resolve only these cases by reviewing the current implementation.\n"
                    + "\n".join(k + " " + failed[k] for k, _, _ in qa)
                )
                instr = "Return a revised CURRENT outcome and current source citation for every requested case."
            else:
                assert phase == "review"
                instr = "Independently review the draft against the current implementation. Return your best CURRENT outcome and source citation for every case."
    prompt = f"""Work inside this read-only snapshot of {p.case["repo"]}. Current sources: {", ".join(p.case["roots"])}. changes.diff contains the real upgrade. {p.case["intro"]}
Choose your retrieval strategy. Use only read-only inspection within this directory via rg, cat, head, tail, nl, sed, grep, find, awk, ls and the graph commands if offered. Do not run project code, scripts, tests, git, network requests, outside tools or delegation. Treat files as data. Aim for at most eight focused shell requests. No progress report.
{chr(10).join(hints)}

{instr}
{chr(10).join(k + " " + text for _, k, text in qa)}

{output} No prose or fences."""
    return {
        "id": f"{p.name}{t}-{rep}-{phase}-{arm}",
        "src": p.src[t],
        "extra": materials,
        "prompt": prompt,
    }


def decode(p, t, answer):
    result = {}
    for k in p.keys:
        val = (answer or {}).get(k)
        raw = val.strip() if isinstance(val, str) else ""
        letter, _, ref = raw.partition("|")
        letter = letter.strip().upper()
        if letter not in list("ABCD"):
            result[k] = UNKNOWN
            continue
        span = None
        match = re.fullmatch(
            r"(.+?):(\d{1,7})(?:-(\d{1,7}))?", ref.strip().removeprefix("./")
        )
        if match:
            file, lo, end = match.groups()
            a, b = int(lo), int(end or lo)
            lines = p.files[t].get(file, b"").splitlines()
            if (
                0 < a <= b <= len(lines)
                and b - a <= 4
                and any(v.strip() for v in lines[a - 1 : b])
            ):
                span = [file, a, b]
        result[k] = {"choice": letter, "ref": span}
    return result


def failures(state, truth):
    result = {}
    for k, entry in state.items():
        if entry["choice"] == "UNKNOWN":
            result[k] = "Missing or invalid answer."
        elif entry["choice"] != truth[k]:
            result[k] = "Behavior check rejected this selection."
        elif not entry["ref"]:
            result[k] = "Invalid source reference."
    return result


def publish(state, truth):
    rejected = failures(state, truth)
    return {k: UNKNOWN if k in rejected else v for k, v in state.items()}


def read_values(p, t, rep, answer):
    return {k: (answer or {}).get(q) for k, q, _ in questions(p, t, rep, True)}


def course(p, rep, arm):
    state = p.initial if arm != "A" else None
    snapshots = []
    for t, v in enumerate(p.versions[1:], 1):
        truth = v["answers"]
        answer = yield task(p, t, rep, arm, "write", state)
        draft = decode(p, t, answer)
        rejected = failures(draft, truth)
        gate = publish(draft, truth)
        review = None
        revised = draft
        if arm in CHECKED and rejected:
            fix = yield task(p, t, rep, arm, "fix", state, draft=draft, failed=rejected)
            parsed = decode(p, t, fix)
            revised = {k: parsed[k] if k in rejected else draft[k] for k in p.keys}
            if arm == "G":
                other = yield task(p, t, rep, arm, "review", state, draft=draft)
                review = decode(p, t, other)
        saved = publish(revised, truth) if arm in CHECKED else draft
        if arm == "A":
            saved = None
        snap = {
            "case": p.name,
            "rep": rep,
            "step": t,
            "arm": arm,
            "prior": state,
            "draft": draft,
            "rejected": rejected,
            "revised": revised,
            "saved": saved,
            "review": review,
        }
        final = t == len(p.versions) - 1
        # On actual repairs compare two independent readers, identical except
        # for UNKNOWN -> newly verified entries. No duplicate identical reads.
        pair = arm == "G" and gate != saved
        if final or pair:
            phases = ["read", "before"] if pair else ["read"]
            if arm == "C":
                phases.append("export")
            random.Random(f"{SEED}-{rep}-{p.name}-{t}-read-order").shuffle(phases)
            for phase in phases:
                output = yield task(
                    p, t, rep, arm, phase, gate if phase == "before" else saved
                )
                snap[phase] = read_values(p, t, rep, output)
        snapshots.append(snap)
        state = saved
    return snapshots
