#!/bin/sh
# Prepare one disposable exercise and print its directory. Never read a caller's graph.
set -eu
case "${1-}" in
    column|decision|repair|session|display) ;;
    *) printf '%s\n' 'Usage: sh scripts/setup.sh column|decision|repair|session|display' >&2
       exit 2 ;;
esac

tkll --version >&2
work=$(mktemp -d "${TMPDIR:-/tmp}/tkll-example.XXXXXXXX")
cd "$work"

# These fixed batches are authorized only inside this new temporary directory.
seed() {
    cat > seed.json
    tkll init > init.json
    tkll apply --preview < seed.json > preview.json
    tkll apply < seed.json > receipt.json
    tkll history > history.json
}

case "$1" in
column)
    printf '%s\n' 'SELECT old_name AS old_name FROM users' > query.sql
    printf '%s\n' 'SELECT old_name FROM ${table}' > report.sql
    printf '%s\n' 'API serializes result keys verbatim.' \
        'Keep old_name until all legacy clients retire.' > contract.md
    contract=$(tkll anchor contract.md)
    read_ref=$(tkll anchor query.sql 1 --columns 8 15)
    output_ref=$(tkll anchor query.sql 1 --columns 20 27)
    report=$(tkll anchor report.sql)
    seed <<JSON
{"baseRevision":0,"author":"exercise","operations":[
  {"op":"create","id":"api","item":{"type":"abstraction","name":"Users API"}},
  {"op":"create","id":"query","item":{"type":"abstraction","name":"User query"}},
  {"op":"create","id":"column","item":{"type":"abstraction","name":"users.old_name"}},
  {"op":"create","id":"field","item":{"type":"abstraction","name":"old_name"}},
  {"op":"create","id":"uses","item":{"type":"relation","from":"api","predicate":"uses","to":"query"}},
  {"op":"create","id":"reads","item":{"type":"relation","from":"query","predicate":"读取","to":"column","sources":[$read_ref]}},
  {"op":"create","id":"outputs","item":{"type":"relation","from":"query","predicate":"outputs","to":"field","sources":[$output_ref]}},
  {"op":"create","id":"contract","item":{"type":"annotation","target":"api","origin":"contract.md","content":"Keep output key old_name until legacy clients retire.","sources":[$contract]}},
  {"op":"create","id":"report","item":{"type":"abstraction","name":"Report query","sources":[$report]}},
  {"op":"create","id":"gap","item":{"type":"annotation","target":"report","origin":"Open question","content":"Which table does the deployment select?"}}
]}
JSON
    ;;
decision)
    cat > policy.md <<'POLICY'
# Users API

Y-67 supersedes Y-55. Removing the alias requires Platform sign-off for this release.

# Operations

R-8 independently requires an export test for this release.
POLICY
    printf '%s\n' 'Y-55  Previous release, Platform approved.' \
        'R-8   This release, export test passed.' > receipts.txt
    gate=$(tkll anchor policy.md 3)
    test_ref=$(tkll anchor policy.md 7)
    seed <<JSON
{"baseRevision":0,"author":"exercise","operations":[
  {"op":"create","id":"api","item":{"type":"abstraction","name":"Users API"}},
  {"op":"create","id":"gate","item":{"type":"annotation","target":"api","origin":"Platform","content":"Y-67 replaces Y-55. Check release sign-off before removing the alias.","sources":[$gate]}},
  {"op":"create","id":"export","item":{"type":"annotation","target":"api","origin":"Operations","content":"R-8 requires an export test.","sources":[$test_ref]}}
]}
JSON
    ;;
repair)
    printf '%s\n' 'begin primary' 'read(key)' 'end primary' \
        'begin copy' 'read(key)' 'end copy' > input.txt
    cp input.txt original.txt
    first=$(tkll anchor input.txt 2)
    tkll anchor input.txt 5 > second.json
    seed <<JSON
{"baseRevision":0,"author":"exercise","operations":[
  {"op":"create","id":"reader","item":{"type":"abstraction","name":"Key reader","sources":[$first,$(cat second.json)]}}
]}
JSON
    # Shift one block and introduce a second, equally plausible copy of the other.
    { printf '%s\n' 'new heading'; cat original.txt; tail -n 3 original.txt; } > input.txt
    ;;
session)
    cat > jobs.txt <<'JOBS'
submit(job): latest = job, names[job] = requestedName(job)
finish(job): on success set successful = job
retain names until export
on eligible completion: fetch the named job directly
on missed or unusable completion: poll and read the session
on session read: export unreported successful PDF using names[successful] if naming enabled
then diagnose an unreported failure of latest
JOBS
    printf '%s\n' 'Naming enabled. Nothing reported yet.' \
        'Submit A with first.pdf. A succeeds. Completion lost.' \
        'Submit B with second.pdf. B fails. Poll fires.' > events.txt
    submit=$(tkll anchor jobs.txt 1)
    finish=$(tkll anchor jobs.txt 2)
    publish=$(tkll anchor jobs.txt 6)
    diagnose=$(tkll anchor jobs.txt 7)
    seed <<JSON
{"baseRevision":0,"author":"exercise","operations":[
  {"op":"create","id":"submit","item":{"type":"abstraction","name":"Submit job"}},
  {"op":"create","id":"finish","item":{"type":"abstraction","name":"Finish job"}},
  {"op":"create","id":"latest","item":{"type":"abstraction","name":"Latest submission"}},
  {"op":"create","id":"successful","item":{"type":"abstraction","name":"Last successful job"}},
  {"op":"create","id":"export","item":{"type":"abstraction","name":"Export PDF"}},
  {"op":"create","id":"diagnose","item":{"type":"abstraction","name":"Report failure"}},
  {"op":"create","id":"submitted","item":{"type":"relation","from":"submit","predicate":"writes","to":"latest","sources":[$submit]}},
  {"op":"create","id":"completed","item":{"type":"relation","from":"finish","predicate":"writes","to":"successful","sources":[$finish]}},
  {"op":"create","id":"publish","item":{"type":"relation","from":"export","predicate":"reads","to":"successful","sources":[$publish]}},
  {"op":"create","id":"failure","item":{"type":"relation","from":"diagnose","predicate":"reads","to":"latest","sources":[$diagnose]}}
]}
JSON
    ;;
display)
    cat > rule.md <<'RULE'
Use structured state for permissions, reminders and verification icons.
Changing a translation must preserve those decisions. Labels may display translated text.
RULE
    cat > sync.ts <<'SYNC'
export function refresh(outdated: boolean) {
  const warning = outdated ? '工作区已更新' : ''
  const canSave = !warning
  const copyDraft = warning.startsWith('工作区已更新')
  return { warning, canSave, copyDraft }
}
SYNC
    cat > icons.ts <<'ICON'
export function verification(state: string) {
  return state === '匹配' ? 'check' : 'warning'
}
ICON
    mkdir before
    cp sync.ts icons.ts before/
    cat > debt.md <<'DEBT'
Under D-4 the UI owner accepted the existing icons.ts verification helper for the
Chinese-only pilot to avoid delaying feedback. Migrate to structured
state before enabling another language. Review any change to this helper.
DEBT
    cat > batch.ts <<'BATCH'
export function batchIcon(state: string) {
  return state === '匹配' ? 'check' : 'warning'
}
export function label(state: string) {
  return 'Status · ' + state
}
export function extension(state: string, render: (text: string) => string) {
  return render(state)
}
BATCH
    rule=$(tkll anchor rule.md)
    exception=$(tkll anchor debt.md)
    prompt=$(tkll anchor sync.ts 2)
    save=$(tkll anchor sync.ts 3)
    reminder=$(tkll anchor sync.ts 4)
    seed <<JSON
{"baseRevision":0,"author":"exercise","operations":[
  {"op":"create","id":"wording","item":{"type":"abstraction","name":"Separate behavior from display","sources":[$rule]}},
  {"op":"create","id":"pilot","item":{"type":"annotation","target":"wording","origin":"UI owner","content":"[debt] D-4 permits one Chinese-only pilot exception. Check debt.md before changing languages or extending coverage.","sources":[$exception]}},
  {"op":"create","id":"sync","item":{"type":"abstraction","name":"Sync warning","sources":[$prompt]}},
  {"op":"create","id":"save","item":{"type":"abstraction","name":"Save eligibility"}},
  {"op":"create","id":"copy","item":{"type":"abstraction","name":"Copy reminder"}},
  {"op":"create","id":"policy","item":{"type":"relation","from":"wording","predicate":"constrains","to":"sync"}},
  {"op":"create","id":"uses-warning","item":{"type":"relation","from":"save","predicate":"reads","to":"sync","sources":[$save]}},
  {"op":"create","id":"tests-prefix","item":{"type":"relation","from":"copy","predicate":"reads","to":"sync","sources":[$reminder]}}
]}
JSON
    ;;
esac

pwd -P
