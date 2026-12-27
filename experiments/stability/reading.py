"""Read a correct dependency inventory at three depths and three distraction levels."""

import ramp
import study


def plan(cases):
    return [
        {"id": c["id"] + "-" + v, "prompt": c[v]} for c in cases for v in ("E", "G")
    ]


def design(cases):
    sizes = {c["id"]: {v: study.measure(c[v]) for v in ("E", "G")} for c in cases}
    assert len(cases) == len(sizes) == 27
    assert all(x["G"] == x["E"] for x in sizes.values())
    assert {c["rep"] for c in cases} == {1, 2, 3}
    return {
        "primary": "Sol. Exact root recovery per question with G (grouped) vs E (interleaved), paired by same case. Luna is an independent secondary check.",
        "design": "Depth 2/4/6 crossed with 0/24/72 distractors and 3 layouts. Fixed delivery; no query tools.",
        "stability": "Compare signed paired effects within each repeat, depth, noise and after dropping each repeat. Ties are not gains. Do not treat related items as independent.",
        "scoring": "No retries for wrong or malformed answers. Eight exact string fields per prompt. Missing or invalid fields fail.",
        "token_counts": sizes,
        "data_hash": study.session.digest(cases),
    }


def main():
    model = study.parse_model()
    ramp.verify(full=True)
    cases = ramp.cases()
    path = study.start(
        model, "reading", ["reading.py", "ramp.py", "ramp_stats.py"], design(cases)
    )
    study.finish(path, study.run(path, "direct", plan(cases)))


if __name__ == "__main__":
    main()
