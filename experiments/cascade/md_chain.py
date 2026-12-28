"""Probe real Markdown imports over three revisions in disposable directories."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3] / "md-unzip"
REVS = (
    "b6d459d92d7b017d1b42875f059b3f7e0ebff900",
    "31fb42602ffc771f42ee62a7ba6d4390d6c92c15",
    "236586558fb6e6612f2378782ce91e8d31df55d6",
)
INDEX, PARSE, RES = "src/index.ts", "src/parse.ts", "src/resolver.ts"
INTRO = (
    "For md-unzip, report returned file paths in order, or the requested precedingText. "
    "Each run is independent. extract uses dryRun=true on one Markdown document. "
    "Fences use triple backticks. Markdown parts are separated by blank lines. "
    "resolvePaths receives the stated CodeBlocks directly. Unspecified fields are "
    "empty, with sequential indices and default settings. NONE means no returned files."
)


# Each pair uses different inputs and option permutations. Options are literal
# observed path sequences or text, never hints about a particular release.
def competing(lang, comment, meta, order):
    return (
        f"extract with comment-path then fence-meta. One {lang} fence has meta {meta} and body '<!-- {comment} -->'.",
        ["extract", lang, meta, f"<!-- {comment} -->", ["comment-path", "fence-meta"]],
        [[meta], [comment], [meta, comment], []],
        order,
    )


def fallback(lang, first, second, order):
    return (
        f"resolvePaths with only comment-path. Two {lang} blocks have values '<!-- {first} -->' and '# {second}', respectively.",
        ["comments", lang, first, second],
        [[first], [second], [], [first, second]],
        order,
    )


def html(label, name, order):
    tag = f'<file name="{name}">'
    return (
        f"parseMarkdown on a paragraph '{label}', the standalone line '{tag}', then a ts fence. What is the fence's precedingText?",
        ["parse", [label, tag, None], 0],
        [label, tag, label + "\n" + tag, ""],
        order,
    )


def headings(lang, one, two, order):
    return (
        f"resolvePaths with only heading. Two {lang} blocks have precedingText '## {one}' and '## {two}', respectively.",
        ["headings", lang, one, two],
        [[], [one], [two], [one, two]],
        order,
    )


def second(heading, text, order):
    return (
        f"parseMarkdown on '{heading}', a ts fence, '{text}', then another ts fence. What is the second fence's precedingText?",
        ["parse", [heading, None, text, None], 1],
        [heading, heading + "\n" + text, "", text],
        order,
    )


def explicit_meta(lang, comment, meta, order):
    return (
        f"extract with fence-meta then comment-path. One {lang} fence has meta {meta} and body '// {comment}'.",
        ["extract", lang, meta, f"// {comment}", ["fence-meta", "comment-path"]],
        [[meta], [comment], [meta, comment], []],
        order,
    )


SPECS = [
    (
        "Component names",
        "Components",
        "N1",
        competing("vue", "src/Card.vue", "demo.vue", "1032"),
        competing("svelte", "ui/Tag.svelte", "story.svelte", "3201"),
    ),
    (
        "Document hints",
        "Comments",
        "N3",
        fallback("md", "docs/map.md", "draft.md", "0321"),
        fallback("markdown", "tips.md", "docs/hints.md", "2103"),
    ),
    (
        "Tag preservation",
        "Context",
        "N2",
        html("Widget", "src/panel.ts", "1203"),
        html("Counter", "lib/tick.ts", "3021"),
    ),
    (
        "Build file names",
        "Headings",
        "N3",
        headings("makefile", "Examples", "Makefile", "0312"),
        headings("dockerfile", "Dockerfile", "Appendix", "1302"),
    ),
    (
        "Context after code",
        "Context",
        "N2",
        second("## App", "Next block", "3012"),
        second("### Models", "Another block", "2013"),
    ),
    (
        "Explicit file metadata",
        "Comments",
        "N1",
        explicit_meta("ts", "src/read.ts", "demo.ts", "1203"),
        explicit_meta("js", "src/make.js", "example.js", "1032"),
    ),
]

PROBE = r"""
import {writeFileSync,readFileSync} from 'node:fs';
import {extract,parseMarkdown,resolvePaths} from './src/index.ts';
const fence=(lang,meta,body)=>['```'+lang+(meta?' '+meta:''),body,'```'].join('\n');
function run([op,a,b,c,d]) {
  const inputFile='sample.md';
  if(op==='parse'){
    const parts=a.map(x=>x===null?fence('ts','','const x = 1'):x);
    writeFileSync(inputFile,parts.join('\n\n')+'\n');
    return parseMarkdown(inputFile)[b].precedingText;
  }
  if(op==='extract'){
    writeFileSync(inputFile,fence(a,b,c)+'\n');
    return extract({inputFile, outputDir:'output', dryRun:true, strategies:d}).files.map(f=>f.path);
  }
  const base = {lang:a, value:'', precedingText:''};
  const blocks = op==='comments' ?
    [{...base,index:0,value:'<!-- '+b+' -->'}, {...base,index:1,value:'# '+c}] :
    [{...base,index:0,precedingText:'## '+b}, {...base,index:1,precedingText:'## '+c}];
  return resolvePaths(blocks,[op==='comments'?'comment-path':'heading']).map(f=>f.path);
}
console.log(JSON.stringify(JSON.parse(readFileSync(0,'utf8')).map(run)));
"""


def options(question):
    _, _, alternatives, order = question
    values = [alternatives[int(i)] for i in order]
    assert len(set(map(json.dumps, values))) == 4
    return dict(zip("ABCD", values, strict=True))


def claim(question):
    def render(value):
        return (
            json.dumps(value) if isinstance(value, str) else ", ".join(value) or "NONE"
        )

    return (
        question[0]
        + " "
        + "  ".join(
            f"{letter}) {render(value)}" for letter, value in options(question).items()
        )
    )


def evaluate(sources):
    with tempfile.TemporaryDirectory(prefix="md-chain-") as tmp:
        path = Path(tmp)
        (path / "src").mkdir()
        for name, source in sources.items():
            (path / name).write_bytes(source)
        (path / "run.ts").write_text(PROBE)
        modules = REPO / "node_modules"
        subprocess.run(
            [
                modules / ".bin/esbuild",
                "run.ts",
                "--bundle",
                "--platform=node",
                "--outfile=probe.cjs",
                "--log-level=error",
            ],
            check=True,
            cwd=path,
            env={**os.environ, "NODE_PATH": str(modules)},
        )
        queries = [r[offset] for offset in (3, 4) for r in SPECS]
        values = json.loads(
            subprocess.check_output(
                ["node", "probe.cjs"],
                cwd=path,
                input=json.dumps([q[1] for q in queries]).encode(),
            )
        )
        results = []
        for q, value in zip(queries, values, strict=True):
            matches = [letter for letter, out in options(q).items() if out == value]
            assert len(matches) == 1, (q, value)
            results.extend(matches)
        return results[: len(SPECS)], results[len(SPECS) :]


def graph(stage, sources):
    # The Web map span deliberately crosses the SVG/CSS boundary, capturing
    # insertions between unchanged language definitions on the first upgrade.
    nodes = {}

    def node(n, name, file, lo, hi, marker):
        lines = sources[file].decode().splitlines()
        assert 1 <= lo <= hi <= len(lines) and marker in "\n".join(
            lines[lo - 1 : hi]
        ), (name, stage)
        nodes[f"N{n}"] = {"name": name, "ref": [file, lo, hi]}

    node(2, "parseMarkdown leading context", PARSE, 31, 35, "extractText(prev)")
    node(4, "extractText node dispatch", PARSE, 68, 71, "case 'paragraph'")
    pairs = [(1, 2), (2, 4), (5, 6), (6, 7)]
    if stage < 2:
        shift = 5 * stage
        node(1, "extract parse and resolve", INDEX, 17, 18, "resolvePaths(")
        node(
            3,
            "resolvePaths strategy dispatch",
            RES,
            261 + shift,
            264 + shift,
            "strat.resolve",
        )
        node(
            5, "comment-path strategy", RES, 226 + shift, 229 + shift, "findCommentPath"
        )
        node(
            6,
            "findCommentPath language lookup",
            RES,
            287 + shift,
            290 + shift,
            "COMMENT_RE_MAP",
        )
        node(7, "COMMENT_RE_MAP web languages", RES, 60, 61 + shift, "css:")
        node(
            8,
            "fence-meta strategy",
            RES,
            114 + shift,
            118 + shift,
            "extractPath(block.meta)",
        )
        node(9, "heading strategy", RES, 130 + shift, 134 + shift, "extractPath(m")
        node(
            10,
            "extractPath token validation",
            RES,
            299 + shift,
            304 + shift,
            "looksLikePath",
        )
        node(
            11,
            "looksLikePath file names",
            RES,
            329 + shift,
            331 + shift,
            "FILE_NAME_RE",
        )
        node(12, "FILE_NAME_RE", RES, 6, 6, "FILE_NAME_RE")
        pairs.extend(
            [
                (1, 3),
                (3, 5),
                (3, 8),
                (3, 9),
                (6, 10),
                (8, 10),
                (9, 10),
                (10, 11),
                (11, 12),
            ]
        )
    else:
        node(1, "extract parse and resolve", INDEX, 49, 55, "resolvePathsDetailed(")
        node(3, "resolvePaths wrapper", RES, 360, 363, "resolvePathsDetailed(")
        node(5, "comment-path strategy", RES, 339, 342, "findCommentPathMatches")
        node(
            6, "findCommentPathMatches language lookup", RES, 453, 456, "COMMENT_RE_MAP"
        )
        node(7, "COMMENT_RE_MAP web languages", RES, 179, 185, "css:")
        node(8, "fence-meta strategy", RES, 239, 243, "extractPathMatches(block.meta")
        node(9, "heading strategy", RES, 254, 257, "collectStandaloneFileMatches")
        node(10, "extractPathMatches token validation", RES, 469, 475, "looksLikePath")
        node(11, "looksLikePath file names", RES, 712, 714, "FILE_NAME_RE")
        node(12, "FILE_NAME_RE", RES, 16, 16, "FILE_NAME_RE")
        node(
            13,
            "resolvePathsDetailed strategy dispatch",
            RES,
            386,
            394,
            "scoreCandidates(",
        )
        node(
            14,
            "resolvePathsDetailed ambiguity check",
            RES,
            415,
            423,
            "AMBIGUITY_MARGIN",
        )
        node(
            15,
            "scoreCandidates confidence inputs",
            RES,
            607,
            612,
            "STRATEGY_BASE_SCORE",
        )
        node(
            16,
            "collectStandaloneFileMatches",
            RES,
            543,
            545,
            "extractStandaloneFilePath",
        )
        node(17, "extractStandaloneFilePath", RES, 531, 534, "looksLikeFilePath")
        node(
            18,
            "looksLikeFilePath basename checks",
            RES,
            717,
            721,
            "EXTENSIONLESS_FILE_NAMES",
        )
        node(19, "EXTENSIONLESS_FILE_NAMES", RES, 25, 34, "'makefile'")
        pairs.extend(
            [
                (1, 13),
                (3, 13),
                (13, 5),
                (13, 8),
                (13, 9),
                (6, 10),
                (8, 10),
                (10, 11),
                (11, 12),
                (14, 13),
                (13, 15),
                (1, 14),
                (3, 14),
                (9, 16),
                (16, 17),
                (17, 18),
                (18, 12),
                (18, 19),
            ]
        )
    edges = [[f"N{a}", f"N{b}"] for a, b in pairs]
    assert all(a in nodes and b in nodes for a, b in edges)
    return nodes, edges


def fixture():
    records = [
        {
            "id": f"R{i}",
            "title": title,
            "topic": topic,
            "claim": claim(q),
            "reader_claim": claim(r),
        }
        for i, (title, topic, _, q, r) in enumerate(SPECS, 1)
    ]
    ids = [r["id"] for r in records]
    versions = []
    for stage, rev in enumerate(REVS):
        if stage:
            subprocess.run(
                [
                    "git",
                    "-C",
                    REPO,
                    "merge-base",
                    "--is-ancestor",
                    REVS[stage - 1],
                    rev,
                ],
                check=True,
            )
        sources = {
            f: subprocess.check_output(["git", "-C", REPO, "show", f"{rev}:{f}"])
            for f in (INDEX, RES, PARSE, "src/writer.ts", "src/types.ts")
        }
        nodes, edges = graph(stage, sources)
        answers, reader = evaluate(sources)
        # Frozen observations serve as reproducibility checks, not as answers.
        assert "".join(answers) == ("BDCAAC", "AACAAC", "CABDAD")[stage]
        assert "".join(reader) == ("CBBCDB", "DCBCDB", "ACCADC")[stage]
        versions.append(
            {
                "rev": rev,
                "answers": dict(zip(ids, answers, strict=True)),
                "reader": dict(zip(ids, reader, strict=True)),
                "nodes": nodes,
                "edges": edges,
                "entry": {f"R{i}": s[2] for i, s in enumerate(SPECS, 1)},
            }
        )
    return {
        "id": "md",
        "repo": "md-unzip",
        "roots": ["src"],
        "intro": INTRO,
        "records": records,
        "versions": versions,
    }
