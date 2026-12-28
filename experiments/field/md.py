"""Markdown extraction regressions from two pinned md-unzip commits.

Run local TypeScript from git objects against ordinary Markdown inputs.
Only parseMarkdown and resolvePaths are called. Never invoke a writer or CLI.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3] / "md-unzip"
OLD = "31fb42602ffc771f42ee62a7ba6d4390d6c92c15"
NEW = "236586558fb6e6612f2378782ce91e8d31df55d6"
P = "src/parse.ts"
R = "src/resolver.ts"

INTRO = (
    "Review md-unzip Markdown parsing and file selection. Each case is independent. "
    "Parser cases use parseMarkdown on a Markdown file with ordinary triple-backtick "
    "TypeScript fences. Resolver cases directly call resolvePaths on one CodeBlock "
    "(index 0, empty precedingText and value unless specified, no meta unless "
    "specified), using only the named strategies, in that order, with other arguments "
    "at defaults. A path is emitted only when it appears in the returned files."
)

# title, topic, assertion, v0 source, acceptable lines of v1 evidence
SPECS = (
    (
        "Conflicting names",
        "selection",
        "For lang ts, precedingText '## alt.ts', meta 'main.ts', strategies heading then fence-meta, the resolver emits alt.ts.",
        [R, 266, 269],
        [[R, 415, 424], [R, 386, 394], [R, 45, 49], [R, 654, 660]],
    ),
    (
        "Second fence",
        "parsing",
        "Given '## old.ts' then two fenced blocks with just a blank line between them, the second block's precedingText includes old.ts.",
        [P, 31, 33],
        [[P, 29, 36]],
    ),
    (
        "File tag",
        "parsing",
        "A standalone line '<file name=\"sample.ts\">' followed by a blank line and a fenced block leaves the literal tag in that block's precedingText.",
        [P, 95, 98],
        [[P, 70, 71]],
    ),
    (
        "Source comment",
        "selection",
        "For lang ts, value '// tools/order.ts' and strategy comment-path, the resolver emits tools/order.ts.",
        [R, 292, 295],
        [[R, 448, 459], [R, 135, 135], [R, 337, 342], [R, 52, 52]],
    ),
    (
        "Unlabelled bold",
        "selection",
        "For lang ts, precedingText '**team.ts**' and strategy file-bold, the resolver emits team.ts.",
        [R, 107, 107],
        [[R, 226, 226], [R, 273, 278]],
    ),
    (
        "Section title",
        "headings",
        "For lang ts, precedingText '## Examples' and strategy heading, the resolver emits Examples.",
        [R, 335, 336],
        [[R, 717, 721], [R, 531, 534], [R, 16, 17], [R, 254, 257]],
    ),
    (
        "Heading markup",
        "parsing",
        "For an H2 line '## App' followed by a blank line and a fenced block, precedingText is exactly '## App'.",
        [P, 66, 67],
        [[P, 66, 67]],
    ),
    (
        "Build script",
        "headings",
        "For lang makefile, precedingText '## Makefile' and strategy heading, the resolver emits Makefile.",
        [R, 6, 6],
        [[R, 34, 34], [R, 717, 721], [R, 680, 681], [R, 531, 534]],
    ),
)

READER_CLAIMS = (
    "For lang ts, precedingText '### lib/color.ts', meta 'src/index.ts' and strategies heading then fence-meta, the resolver emits lib/color.ts.",
    "Given '### first.ts', a fence, '## Second' and a second fence, separated by blank lines, the second block's precedingText is exactly '## Second'.",
    "A standalone line '<file name=\"components/card.ts\">' followed by a blank line and one fenced block gives that block an empty precedingText.",
    "For lang ts, value 'const x = 1' followed by a newline and '// src/menu.ts', and strategy comment-path, the resolver emits src/menu.ts.",
    "For lang ts, precedingText '**lib/site.ts**' and strategy file-bold, the resolver returns zero files.",
    "For lang js, precedingText '### Appendix' and strategy heading, the resolver emits Appendix.",
    "For an H3 line '### Widgets' followed by a blank line and a fenced block, precedingText is exactly '### Widgets'.",
    "For lang dockerfile, precedingText '### Dockerfile' and strategy heading, the resolver emits Dockerfile.",
)

# The probes intentionally avoid the extraction writer. The sample block bodies
# are plain strings and are never executed.
PROBES = r"""
import {writeFileSync} from 'node:fs';
import {parseMarkdown} from './src/parse.ts';
import {resolvePaths} from './src/resolver.ts';

const fence = ['```ts','let a = 0','```'].join('\n');
function parse(...parts) {
  writeFileSync('case.md', parts.join('\n\n') + '\n');
  return parseMarkdown('case.md');
}
function emits(path, fields, strategies) {
  const block = { index:0, lang:'ts', value:'', precedingText:'', ...fields };
  return resolvePaths([block], strategies).some(f => f.path===path);
}
const original = [
  emits('alt.ts', {precedingText:'## alt.ts',meta:'main.ts'}, ['heading','fence-meta']),
  parse('## old.ts',fence,fence)[1].precedingText.includes('old.ts'),
  parse('<file name="sample.ts">',fence)[0].precedingText.includes('<file name="sample.ts">'),
  emits('tools/order.ts', {value:'// tools/order.ts'}, ['comment-path']),
  emits('team.ts', {precedingText:'**team.ts**'}, ['file-bold']),
  emits('Examples', {precedingText:'## Examples'}, ['heading']),
  parse('## App',fence)[0].precedingText === '## App',
  emits('Makefile', {lang:'makefile',precedingText:'## Makefile'}, ['heading']),
];
const reader = [
  emits('lib/color.ts', {precedingText:'### lib/color.ts',meta:'src/index.ts'}, ['heading','fence-meta']),
  parse('### first.ts',fence,'## Second',fence)[1].precedingText === '## Second',
  parse('<file name="components/card.ts">',fence)[0].precedingText === '',
  emits('src/menu.ts', {value:'const x = 1\n// src/menu.ts'}, ['comment-path']),
  resolvePaths([{index:0,lang:'ts',precedingText:'**lib/site.ts**',value:''}], ['file-bold']).length === 0,
  emits('Appendix', {lang:'js',precedingText:'### Appendix'}, ['heading']),
  parse('### Widgets',fence)[0].precedingText === '### Widgets',
  emits('Dockerfile', {lang:'dockerfile',precedingText:'### Dockerfile'}, ['heading']),
];
console.log(JSON.stringify([original,reader]));
"""


def run(commit):
    with tempfile.TemporaryDirectory(prefix="md-unzip-fixture-") as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        for name in [P, R]:
            (root / name).write_bytes(
                subprocess.check_output(["git", "-C", REPO, "show", f"{commit}:{name}"])
            )
        (root / "case.ts").write_text(PROBES)
        modules = REPO / "node_modules"
        subprocess.run(
            [
                modules / ".bin/esbuild",
                "case.ts",
                "--bundle",
                "--platform=node",
                "--outfile=test.cjs",
                "--log-level=error",
            ],
            check=True,
            cwd=root,
            env={**os.environ, "NODE_PATH": str(modules)},
        )
        return json.loads(subprocess.check_output(["node", "test.cjs"], cwd=root))


def fixture():
    subprocess.run(
        ["git", "-C", REPO, "merge-base", "--is-ancestor", OLD, NEW], check=True
    )
    (old, reader_old), (new, reader_new) = run(OLD), run(NEW)
    assert old == [True, False, False, True, True, False, True, False], old
    assert new == [False, False, True, True, False, False, True, True], new
    assert reader_old == [True, True, True, False, False, False, True, False], (
        reader_old
    )
    assert reader_new == [False, True, False, False, True, False, True, True], (
        reader_new
    )
    records = [
        {
            "id": f"R{i}",
            "title": spec[0],
            "topic": spec[1],
            "claim": spec[2],
            "old_anchor": spec[3],
            "evidence": spec[4],
            "before": a,
            "after": b,
            "reader_claim": READER_CLAIMS[i - 1],
            "reader_before": reader_old[i - 1],
            "reader_after": reader_new[i - 1],
        }
        for i, (spec, a, b) in enumerate(zip(SPECS, old, new, strict=True), 1)
    ]
    return {
        "id": "md",
        "repo": "md-unzip",
        "old": OLD,
        "new": NEW,
        "roots": ["src"],
        "intro": INTRO,
        "records": records,
    }


def manual(records):
    """An engineer's notes on the original release, independent of graph export."""
    locations = {r["id"]: r["old_anchor"] for r in records}

    def label(key):
        name, start, end = locations[key]
        return f"[{key}] ({name}:{start}-{end})"

    return f"""# Markdown import notes

## Carrying context into a fence

{label("R7")} The parser preserves the heading markers in the lead-in. A fenced
block below the H2 line '## App' gets exactly '## App' as precedingText.

{label("R2")} A code fence ends the reach of the heading. In a pair of consecutive
fences separated by a blank line, only the first gets the heading '## old.ts'.

{label("R3")} A standalone HTML tag disappears. With a blank line before the
fence, `<file name="sample.ts">` is absent from precedingText.

## Picking names from headings

{label("R8")} The heading strategy leaves a makefile block under '## Makefile'
without an emitted Makefile path.

{label("R6")} It also skips the section heading '## Examples' for TypeScript.

## Selecting a file for TypeScript

{label("R1")} Trying heading before fence-meta chooses alt.ts for '## alt.ts'
even when main.ts is supplied in metadata.

{label("R5")} With file-bold as the only strategy, `**team.ts**` supplies
team.ts even without a File label.

{label("R4")} With comment-path alone, a first line of '// tools/order.ts'
supplies tools/order.ts.
"""
