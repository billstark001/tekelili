use serde_json::{Value, json};
use std::fs;
use std::io::Write;
use std::process::{Command, Output, Stdio};
use tempfile::{TempDir, tempdir};

struct Workspace(TempDir);

impl Workspace {
    fn init() -> Self {
        let ws = Self(tempdir().unwrap());
        assert_eq!(ws.ok(&["init"], None)["revision"], 0);
        ws
    }

    fn run(&self, args: &[&str], input: Option<Value>) -> Output {
        let mut child = Command::new(env!("CARGO_BIN_EXE_tkll"))
            .args(["--json", "--root"])
            .arg(self.0.path())
            .args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        if let Some(value) = input {
            let mut stdin = child.stdin.take().unwrap();
            write!(stdin, "{value}").unwrap();
        }
        child.wait_with_output().unwrap()
    }

    fn ok(&self, args: &[&str], input: Option<Value>) -> Value {
        let out = self.run(args, input);
        assert!(
            out.status.success(),
            "{args:?}: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        serde_json::from_slice(&out.stdout).unwrap()
    }

    fn snapshot(&self) -> Vec<u8> {
        fs::read(self.0.path().join(".tekelili/graph.json")).unwrap()
    }

    fn rejected(&self, args: &[&str], input: Option<Value>, reason: &str) {
        let before = self.snapshot();
        let out = self.run(args, input);
        let error = String::from_utf8_lossy(&out.stderr);
        assert!(
            !out.status.success() && error.contains(reason),
            "{args:?}: {error}"
        );
        assert_eq!(self.snapshot(), before);
    }
}

fn batch(rev: u64, ops: Vec<Value>) -> Value {
    json!({"baseRevision":rev,"author":"reviewer","operations":ops})
}

fn node(id: &str) -> Value {
    json!({"op":"create","id":id,"item":{"type":"abstraction","name":id}})
}

#[test]
fn only_one_writer_can_publish_against_the_same_revision() {
    let ws = Workspace::init();
    let gate = std::sync::Barrier::new(2);
    let submit = |id| {
        gate.wait();
        ws.run(&["apply"], Some(batch(0, vec![node(id)])))
    };
    let (a, b) = std::thread::scope(|scope| {
        let first = scope.spawn(|| submit("A"));
        let second = submit("B");
        (first.join().unwrap(), second)
    });
    let (winner, loser) = if a.status.success() {
        ("A", b)
    } else {
        assert!(b.status.success());
        ("B", a)
    };
    assert!(!loser.status.success());
    assert!(String::from_utf8_lossy(&loser.stderr).contains("revision conflict"));
    let final_state = ws.ok(&["find"], None);
    assert_eq!(final_state["revision"], 1);
    assert_eq!(final_state["matches"], json!([winner]));
}

fn link(id: &str, from: &str, predicate: &str, to: &str) -> Value {
    json!({"op":"create","id":id,"item":{"type":"relation","from":from,"predicate":predicate,"to":to}})
}

#[test]
fn preview_edit_conflict_and_undo() {
    let ws = Workspace::init();
    ws.rejected(&["init"], None, "exists");
    let before = ws.snapshot();
    let first = batch(0, vec![node("A"), node("B")]);
    let preview = ws.ok(&["apply", "--preview"], Some(first.clone()));
    assert_eq!(preview["preview"]["changes"].as_array().unwrap().len(), 2);
    assert_eq!(ws.snapshot(), before);
    assert_eq!(ws.ok(&["apply"], Some(first.clone()))["revision"], 1);
    ws.rejected(&["apply"], Some(first), "revision conflict");

    let rename = json!({"op":"update","id":"A","item":{"type":"abstraction","name":"Alias"}});
    let delete = json!({"op":"delete","id":"B"});
    let second = batch(1, vec![rename, delete, node("C")]);
    ws.ok(&["apply"], Some(second));
    let history = ws.ok(&["history"], None);
    assert_eq!(history["author"], "reviewer");
    assert_eq!(history["changes"][0]["before"]["name"], "A");
    assert_eq!(history["changes"][0]["after"]["name"], "Alias");
    assert_eq!(ws.ok(&["find", "aLiaS"], None)["matches"], json!(["A"]));
    ws.rejected(&["apply"], Some(batch(2, vec![node("B")])), "retired");
    ws.rejected(&["undo", "--base-revision", "1"], None, "revision conflict");
    let undo = ws.ok(&["undo", "--base-revision", "2"], None);
    assert_eq!(undo["revision"], 3);
    let restored = ws.ok(&["find"], None);
    assert_eq!(restored["matches"], json!(["A", "B"]));
    assert_eq!(restored["items"]["A"]["name"], "A");
    ws.rejected(&["apply"], Some(batch(3, vec![node("C")])), "retired");
}

#[test]
fn validate_whole_batch_without_partial_changes() {
    let ws = Workspace::init();
    let pin = json!({"op":"create","id":"p","item":{"type":"placement","target":"A",
        "level":0,"primary":true,"center":[1,2],"size":[3,4]}});
    let note = json!({"op":"create","id":"note","item":{"type":"annotation",
        "target":"ab","origin":"design","content":"保留旧接口"}});
    // Forward references in the same batch are valid.
    let initial = batch(
        0,
        vec![
            pin.clone(),
            note,
            link("ab", "A", "tkll:contains", "B"),
            node("A"),
            node("B"),
        ],
    );
    ws.ok(&["apply"], Some(initial));
    let view = ws.ok(&["show", "A"], None);
    assert_eq!(view["items"]["p"]["level"], 0);
    assert_eq!(view["items"]["note"]["content"], "保留旧接口");
    assert_eq!(view["items"]["B"]["type"], "abstraction");
    let note_view = ws.ok(&["show", "note"], None);
    for id in ["A", "B", "ab", "note"] {
        assert!(note_view["items"][id].is_object());
    }
    let mut duplicate = pin;
    duplicate["id"] = json!("p2");
    for (bad, reason) in [
        (duplicate, "primary"),
        (link("ba", "B", "tkll:contains", "A"), "cycle"),
        (link("wrong", "p", "uses", "A"), "endpoint"),
        (json!({"op":"delete","id":"ab"}), "annotation target"),
        (node("A"), "duplicate"),
    ] {
        ws.rejected(
            &["apply"],
            Some(batch(1, vec![node("tentative"), bad])),
            reason,
        );
    }
    ws.ok(
        &["apply"],
        Some(batch(1, vec![json!({"op":"delete","id":"p"})])),
    );
    assert_eq!(ws.ok(&["show", "A"], None)["items"]["ab"]["to"], "B");
}

#[test]
fn incoming_outgoing_and_cycles() {
    let ws = Workspace::init();
    let graph = batch(
        0,
        vec![
            node("A"),
            node("B"),
            node("C"),
            link("ab", "A", "uses", "B"),
            link("bc", "B", "reads", "C"),
            link("ca", "C", "uses", "A"),
        ],
    );
    ws.ok(&["apply"], Some(graph));
    let incoming = ws.ok(&["expand", "B", "--incoming"], None);
    assert_eq!(incoming["distance"], json!({"A":1,"B":0}));
    assert_eq!(incoming["truncated"], true);
    let filtered = ws.ok(&["expand", "B", "--outgoing", "--relation", "reads"], None);
    assert_eq!(filtered["distance"], json!({"B":0,"C":1}));
    assert_eq!(filtered["truncated"], false);
    let cycle = ws.ok(&["expand", "A", "--outgoing", "--depth", "2"], None);
    assert_eq!(cycle["distance"], json!({"A":0,"B":1,"C":2}));
    assert_eq!(cycle["items"]["ca"]["to"], "A");
    assert_eq!(cycle["truncated"], false);
}

#[test]
fn utf8_ranges_depend_only_on_selected_text_and_inputs_are_rechecked() {
    let ws = Workspace::init();
    let path = ws.0.path().join("field.sql");
    fs::write(&path, "header\n列名 old AS old\n").unwrap();
    let mut ops = vec![node("query"), node("col"), node("alias")];
    for (id, target, start, end) in [("reads", "col", "4", "6"), ("outputs", "alias", "11", "13")] {
        let anchor = ws.ok(&["anchor", "field.sql", "2", "--columns", start, end], None);
        let mut edge = link(id, "query", id, target);
        edge["item"]["sources"] = json!([anchor]);
        ops.push(edge);
    }
    ws.ok(&["apply"], Some(batch(0, ops)));
    let hit = ws.ok(&["find", "--source", "field.sql:2:11"], None);
    assert_eq!(hit["matches"], json!(["outputs"]));
    let span = ws.ok(&["find", "--source", "field.sql:2:11-13"], None);
    assert_eq!(hit, span);
    let both = ws.ok(&["find", "--source", "field.sql:1-2"], None);
    assert_eq!(both["matches"], json!(["outputs", "reads"]));
    assert_eq!(hit["items"]["alias"]["name"], "alias");
    assert_eq!(hit["items"]["query"]["name"], "query");
    let check = |id| ws.ok(&["status", id], None)["checks"][0]["matches"].clone();
    assert_eq!(check("reads"), true);
    let source = ws.ok(&["anchor", "field.sql"], None);
    let mut change = batch(1, vec![node("new")]);
    change["inputs"] = json!([source]);
    ws.ok(&["apply", "--preview"], Some(change.clone()));
    fs::write(&path, "header\n列名 new AS old\n").unwrap();
    assert_eq!(check("outputs"), true);
    assert_eq!(check("reads"), false);
    ws.rejected(&["apply"], Some(change), "content changed");
    fs::remove_file(path).unwrap();
    assert_eq!(check("outputs"), false);
    ws.rejected(&["anchor", ".tekelili/graph.json"], None, "outside");
}

#[test]
fn preview_and_apply_reject_changed_new_evidence() {
    let ws = Workspace::init();
    let path = ws.0.path().join("input.txt");
    fs::write(&path, "alpha\nbeta\n").unwrap();
    let anchor = ws.ok(&["anchor", "input.txt", "1", "2"], None);
    let mut op = node("A");
    op["item"]["sources"] = json!([anchor]);
    let change = batch(0, vec![op]);
    fs::write(&path, "alpha\ngamma\n").unwrap();
    for flags in [&["apply", "--preview"][..], &["apply"][..]] {
        ws.rejected(flags, Some(change.clone()), "content changed");
    }
    ws.rejected(&["anchor", "../input.txt"], None, "project-relative");
    ws.rejected(
        &["anchor", "input.txt", "1", "2", "--columns", "1", "3"],
        None,
        "single line",
    );
    ws.rejected(
        &["anchor", "input.txt", "2", "--columns", "2", "6"],
        None,
        "column outside line",
    );
}

#[test]
fn empty_diff_does_not_displace_undo_or_retire_unpublished_ids() {
    let ws = Workspace::init();
    ws.ok(&["apply"], Some(batch(0, vec![node("A")])));
    let mut unchanged = node("A");
    unchanged["op"] = json!("update");
    ws.rejected(&["apply"], Some(batch(1, vec![unchanged])), "no changes");
    let ephemeral = batch(
        1,
        vec![node("B"), json!({"op":"delete","id":"B"}), node("C")],
    );
    ws.rejected(
        &["apply", "--preview"],
        Some(ephemeral.clone()),
        "same batch",
    );
    ws.rejected(&["apply"], Some(ephemeral), "same batch");
    ws.ok(&["undo", "--base-revision", "1"], None);
    assert_eq!(ws.ok(&["find"], None)["items"], json!({}));
    ws.ok(&["apply"], Some(batch(2, vec![node("B")])));
}

#[cfg(unix)]
#[test]
fn init_never_replaces_a_dangling_link() {
    let ws = Workspace(tempdir().unwrap());
    let graph = ws.0.path().join("graph.json");
    std::os::unix::fs::symlink("missing", &graph).unwrap();
    let result = ws.run(&["--graph", graph.to_str().unwrap(), "init"], None);
    assert!(!result.status.success());
    assert!(graph.is_symlink());
}

#[test]
fn malformed_graph_cannot_lose_duplicate_ids_on_write() {
    let ws = Workspace::init();
    let duplicate = r#"{"revision":0,"items":{"X":{"type":"abstraction","name":"first"},"X":{"type":"abstraction","name":"last"}}}"#;
    for graph in [
        format!(r#"{{"current":{duplicate}}}"#),
        format!(r#"{{"current":{{"revision":1,"items":{{}}}},"previous":{duplicate}}}"#),
    ] {
        fs::write(ws.0.path().join(".tekelili/graph.json"), graph).unwrap();
        ws.rejected(
            &["apply"],
            Some(batch(0, vec![node("Y")])),
            "duplicate id X",
        );
    }
}

#[test]
fn split_and_merge_retarget_existing_edges_as_one_change() {
    let ws = Workspace::init();
    let mut edge = link("read", "consumer", "reads", "amount");
    let note = json!({"op":"create","id":"why","item":{
        "type":"annotation","target":"read","origin":"owner","content":"requires tax included"
    }});
    ws.ok(
        &["apply"],
        Some(batch(
            0,
            vec![node("consumer"), node("amount"), edge.clone(), note],
        )),
    );
    edge["op"] = json!("update");
    edge["item"]["to"] = json!("gross");
    let split = batch(1, vec![node("gross"), edge.clone()]);
    let preview = ws.ok(&["apply", "--preview"], Some(split.clone()));
    assert_eq!(preview["preview"]["unchangedReferences"], json!(["why"]));
    ws.ok(&["apply"], Some(split));
    let split_view = ws.ok(&["show", "why"], None);
    assert_eq!(split_view["items"]["read"]["to"], "gross");
    edge["item"]["to"] = json!("amount");
    let merge = batch(2, vec![json!({"op":"delete","id":"gross"}), edge]);
    ws.ok(&["apply"], Some(merge));
    assert_eq!(
        ws.ok(&["show", "why"], None)["items"]["read"]["to"],
        "amount"
    );
    ws.ok(&["undo", "--base-revision", "3"], None);
    assert_eq!(ws.ok(&["show", "why"], None)["items"], split_view["items"]);
}

#[test]
fn sql_migration_preserves_the_api_contract_and_unresolved_report() {
    let ws = Workspace::init();
    let contract = "旧客户端全部退役前，接口必须返回 old_name。";
    let gap = "缺少部署配置，待确认 ${table} 指向 users 还是 archive_users。";
    let report_sql = "SELECT old_name FROM ${table}";
    fs::write(ws.0.path().join("report.sql"), report_sql).unwrap();
    let report = ws.ok(&["anchor", "report.sql", "1"], None);
    let mut ops = vec![
        node("api"),
        node("query"),
        node("report"),
        link("uses", "api", "使用", "query"),
        link("value", "field", "取值自", "column"),
        json!({"op":"create","id":"contract","item":{"type":"annotation","target":"api",
            "origin":"接口约定","content":contract}}),
        json!({"op":"create","id":"gap","item":{"type":"annotation","target":"report",
            "origin":"待调查","content":gap,"sources":[report]}}),
    ];
    for (rev, column, alias) in [
        (0, "old_name", Some("old_name")),
        (1, "new_name", Some("old_name")),
        (2, "new_name", None),
    ] {
        let suffix = alias.map(|name| format!(" AS {name}")).unwrap_or_default();
        let sql = format!("SELECT {column}{suffix} FROM users");
        fs::write(ws.0.path().join("query.sql"), sql).unwrap();
        let op = if rev == 0 { "create" } else { "update" };
        let field = alias.unwrap_or(column);
        let physical = format!("users.{column}");
        for (id, name) in [("column", physical.as_str()), ("field", field)] {
            ops.push(json!({"op":op,"id":id,"item":{"type":"abstraction","name":name}}));
        }
        let read = ["8", "15"];
        let output = if alias.is_some() { ["20", "27"] } else { read };
        for (mut edge, [start, end]) in [
            (link("reads", "query", "读取", "column"), read),
            (link("outputs", "query", "输出", "field"), output),
        ] {
            let source = ws.ok(&["anchor", "query.sql", "1", "--columns", start, end], None);
            edge["op"] = json!(op);
            edge["item"]["sources"] = json!([source]);
            ops.push(edge);
        }
        ws.ok(&["apply"], Some(batch(rev, std::mem::take(&mut ops))));
        let view = ws.ok(&["expand", "api", "--outgoing", "--depth", "2"], None);
        assert_eq!(view["items"]["contract"]["content"], contract);
        assert_eq!(view["items"]["column"]["name"], physical);
        assert_eq!(view["items"]["field"]["name"], field);
        if alias.is_some() {
            for (at, id, target) in [
                ("query.sql:1:8", "reads", "column"),
                ("query.sql:1:20", "outputs", "field"),
            ] {
                let hit = ws.ok(&["find", "--source", at], None);
                assert_eq!(hit["matches"], json!([id]));
                assert_eq!(hit["items"]["query"]["name"], "query");
                assert_eq!(hit["items"][target], view["items"][target]);
            }
        }
    }
    let merged = ws.ok(&["find", "--source", "query.sql:1:8"], None);
    assert_eq!(merged["matches"], json!(["outputs", "reads"]));
    let readers = ws.ok(
        &["expand", "column", "--incoming", "--relation", "读取"],
        None,
    );
    assert_eq!(readers["distance"], json!({"column":0,"query":1}));
    let unresolved = ws.ok(&["find", "--source", "report.sql:1"], None);
    assert_eq!(unresolved["items"]["gap"]["content"], gap);
}

#[test]
fn repair_one_range_without_accepting_an_ambiguous_sibling() {
    let ws = Workspace::init();
    let path = ws.0.path().join("input");
    let block = "head\n列值 old AS old\ntail\n";
    let repeat = "begin\nsame\nend\n";
    fs::write(&path, format!("{block}{repeat}")).unwrap();
    let first = ws.ok(&["anchor", "input", "2", "--columns", "11", "13"], None);
    let second = ws.ok(&["anchor", "input", "5"], None);
    let mut record = node("alias");
    record["item"]["sources"] = json!([first, second]);
    ws.ok(&["apply"], Some(batch(0, vec![record.clone()])));
    let modified = format!("intro\n{block}{repeat}{repeat}");
    fs::write(&path, &modified).unwrap();
    let before = ws.snapshot();
    let status = ws.ok(&["status", "alias", "--candidates"], None);
    let checks = &status["checks"];
    assert_eq!(checks[0]["source"], first);
    assert_eq!(checks[0]["sourceIndex"], 0);
    assert_eq!(checks[0]["matches"], false);
    assert_eq!(checks[0]["candidateAt"], "input:3:11-13");
    assert_eq!(
        checks[0]["candidate"],
        ws.ok(&["anchor", "input", "3", "--columns", "11", "13"], None)
    );
    assert_eq!(checks[1]["matches"], false);
    assert!(checks[1]["candidate"].is_null());
    assert_eq!(checks[1]["reason"], "ambiguous context");
    assert_eq!(ws.snapshot(), before);

    record["op"] = json!("update");
    record["item"]["sources"][0] = checks[0]["candidate"].clone();
    let change = batch(1, vec![record.clone()]);
    let preview = ws.ok(&["apply", "--preview"], Some(change.clone()));
    assert_eq!(ws.snapshot(), before);

    // The candidate did not move again, but it is no longer unique.
    fs::write(&path, format!("{modified}{block}")).unwrap();
    ws.rejected(&["apply"], Some(change.clone()), "file version changed");
    fs::write(&path, modified).unwrap();

    // Explicit inputs, changed claims and new duplicates are never exempt.
    let mut input = change.clone();
    input["inputs"] = json!([second]);
    ws.rejected(&["apply"], Some(input), "content changed");
    let mut edit = record.clone();
    edit["item"]["name"] = json!("new claim");
    ws.rejected(&["apply"], Some(batch(1, vec![edit])), "content changed");
    record["item"]["sources"]
        .as_array_mut()
        .unwrap()
        .push(second.clone());
    ws.rejected(
        &["apply", "--preview"],
        Some(batch(1, vec![record])),
        "content changed",
    );

    ws.ok(&["apply"], Some(change));
    assert_eq!(ws.ok(&["history"], None), preview["preview"]);
    let partial = ws.ok(&["status", "alias", "--candidates"], None);
    assert_eq!(partial["checks"][0]["matches"], true);
    assert_eq!(partial["checks"][1]["matches"], false);
    assert_eq!(partial["checks"][1]["source"], second);
    ws.ok(&["undo", "--base-revision", "2"], None);
    assert_eq!(ws.ok(&["status", "--candidates"], None)["checks"], *checks);
}

#[test]
fn markdown_decision_lookup_survives_supersession_and_warns_on_stale_evidence() {
    let ws = Workspace::init();
    let path = ws.0.path().join("decisions.md");
    fs::write(&path, "# 发布\nY-55 要求阶段检查\n签收记录\n").unwrap();
    let mut note = json!({"op":"create","id":"release","item":{
        "type":"annotation","target":"api","origin":"平台组","content":"Y-55 要求阶段检查",
        "sources":[ws.ok(&["anchor","decisions.md","2"],None)]
    }});
    let parallel = json!({"op":"create","id":"manual","item":{
        "type":"annotation","target":"api","origin":"维护者","content":"保留兼容别名"
    }});
    ws.ok(
        &["apply"],
        Some(batch(0, vec![node("api"), note.clone(), parallel])),
    );
    let rule = "Y-67 取代 Y-55，移除前要取得平台签收。\n未附回执。";
    let document = format!("# 发布\n\n{rule}\n\n## 下一节\n");
    fs::write(&path, &document).unwrap();
    note["op"] = json!("update");
    note["item"]["content"] = json!(rule);
    note["item"]["sources"][0] = ws.ok(&["anchor", "decisions.md", "3", "4"], None);
    ws.ok(&["apply"], Some(batch(1, vec![note.clone()])));
    ws.ok(&["apply"], Some(batch(2, vec![node("unrelated-Y-55")])));
    let before = ws.snapshot();
    let by_target = ws.ok(&["find", "--target", "api"], None);
    assert_eq!(by_target["matches"], json!(["manual", "release"]));
    assert_eq!(by_target["noteChecks"]["manual"], json!([]));
    for args in [
        &["find", "--notes", "y-55"][..],
        &["find", "--notes", "Y-67", "--target", "api"],
        &["find", "--notes", "平台组", "--source", "decisions.md:3"],
    ] {
        let found = ws.ok(&[args, &["--full-digests"]].concat(), None);
        assert_eq!(found["matches"], json!(["release"]));
        assert_eq!(found["items"]["release"], note["item"]);
        assert_eq!(found["noteChecks"]["release"][0]["matches"], true);
    }
    assert_eq!(
        ws.ok(&["find", "--source", "decisions.md:4"], None)["items"]["api"]["name"],
        "api"
    );
    fs::write(&path, document.replace("# 发布", "# 已废止")).unwrap();
    let moved = ws.ok(&["find", "--notes", "Y-55"], None);
    let check = &moved["noteChecks"]["release"][0];
    assert_eq!(check["matches"], true);
    assert_eq!(check["contextMatches"], false);
    assert!(check["warning"].is_string());

    fs::write(&path, format!("说明\n{document}")).unwrap();
    let result = ws.ok(&["status", "release", "--candidates"], None);
    assert_eq!(result["checks"][0]["candidateAt"], "decisions.md:4-5");
    fs::write(&path, document.replace("平台签收", "管理员签收")).unwrap();
    let stale = ws.ok(&["find", "--notes", "Y-55"], None);
    assert_eq!(stale["noteChecks"]["release"][0]["matches"], false);
    let check = ws.ok(&["status", "release", "--candidates"], None);
    assert!(check["checks"][0]["candidate"].is_null());
    assert_eq!(ws.snapshot(), before);

    let renamed = ws.0.path().join("policy.md");
    fs::rename(&path, &renamed).unwrap();
    let check = ws.ok(&["status", "release", "--candidates"], None);
    assert_eq!(check["checks"][0]["matches"], false);
    assert!(check["checks"][0]["candidate"].is_null());
    assert_eq!(check["checks"][0]["source"], note["item"]["sources"][0]);
    note["item"]["sources"][0] = ws.ok(&["anchor", "policy.md", "3", "4"], None);
    note["item"]["content"] = json!(rule.replace("平台签收", "管理员签收"));
    ws.ok(&["apply"], Some(batch(3, vec![note])));
    let fixed = ws.ok(&["find", "--target", "api", "Y-55"], None);
    assert_eq!(fixed["noteChecks"]["release"][0]["matches"], true);
    assert_eq!(fixed["noteChecks"]["release"][0]["at"], "policy.md:3-4");
}

#[test]
fn ranges_require_their_own_baseline_for_new_writes() {
    let ws = Workspace::init();
    let path = ws.0.path().join("input");
    fs::write(&path, "before\nkey\nafter\n").unwrap();
    let file = ws.ok(&["anchor", "input"], None);
    let range = ws.ok(&["anchor", "input", "2"], None);
    assert_eq!(file["sha256"], range["file_sha256"]);
    let old = json!({"path":"input","start":2,"sha256":range["sha256"]});
    let mut op = node("legacy");
    op["item"]["sources"] = json!([old]);
    ws.rejected(
        &["apply"],
        Some(batch(0, vec![op.clone()])),
        "missing file version",
    );
    let mut invalid = file.clone();
    invalid["file_sha256"] = json!("0".repeat(64));
    let mut with_input = batch(0, vec![op.clone()]);
    with_input["inputs"] = json!([invalid]);
    ws.rejected(&["apply"], Some(with_input.clone()), "whole-file source");
    with_input["inputs"] = json!([file]);
    // Additional inputs are independent preconditions. They cannot supply
    // missing metadata for an incomplete reference.
    for args in [&["apply", "--preview"][..], &["apply"][..]] {
        ws.rejected(args, Some(with_input.clone()), "missing file version");
    }

    let graph = json!({"current":{"revision":1,"items":{"legacy":op["item"]}}});
    fs::write(ws.0.path().join(".tekelili/graph.json"), graph.to_string()).unwrap();
    fs::write(&path, "intro\nbefore\nkey\nafter\n").unwrap();
    let check = ws.ok(&["status", "--candidates"], None);
    assert_eq!(check["checks"][0]["matches"], false);
    assert_eq!(check["checks"][0]["source"], old);
    assert!(check["checks"][0]["candidate"].is_null());
    assert!(check["checks"][0]["warning"].is_string());
}

#[test]
fn location_check_does_not_validate_configuration_or_discover_consumers() {
    let ws = Workspace::init();
    let root = ws.0.path();
    fs::write(root.join("client"), "start\nread(field)\nfinish\n").unwrap();
    fs::write(root.join("config"), "field = a").unwrap();
    let mut op = node("reads-a");
    op["item"]["sources"] = json!([
        ws.ok(&["anchor", "client", "2"], None),
        ws.ok(&["anchor", "config"], None)
    ]);
    ws.ok(&["apply"], Some(batch(0, vec![op])));
    fs::write(root.join("config"), "field = b").unwrap();
    fs::write(root.join("another"), "read(field)").unwrap();
    let result = ws.ok(&["status", "--candidates"], None);
    assert_eq!(result["checks"].as_array().unwrap().len(), 2);
    assert_eq!(result["checks"][0]["matches"], true);
    assert_eq!(result["checks"][1]["matches"], false);
    assert_eq!(result["scope"], "recorded source ranges only");
    assert!(result["review"].as_str().unwrap().contains("unverified"));
}

#[test]
fn custom_graph_and_its_lock_are_excluded_from_sources() {
    let ws = Workspace::init();
    let graph = ws.0.path().join("state/graph.json");
    let file = graph.to_str().unwrap();
    ws.ok(&["--graph", file, "init"], None);
    for path in ["state/graph.json", "state/.graph.json.lock"] {
        ws.rejected(
            &["--graph", file, "anchor", path],
            None,
            "outside graph storage",
        );
    }
}

#[test]
fn anchor_warns_about_missing_relocation_context_without_changing_the_reference() {
    let ws = Workspace::init();
    fs::write(
        ws.0.path().join("a.md"),
        "# Title\n\nText\n\n---\nBody\n}\nEnd\n",
    )
    .unwrap();
    for (line, weak) in [
        ("1", true),
        ("3", false),
        ("6", true),
        ("7", false),
        ("8", true),
    ] {
        let out = ws.run(&["anchor", "a.md", line], None);
        assert!(out.status.success());
        let source: Value = serde_json::from_slice(&out.stdout).unwrap();
        let warning = String::from_utf8(out.stderr).unwrap();
        assert_eq!(source.get("context_sha256").is_none(), weak);
        if weak {
            assert!(warning.contains(&format!("a.md:{line}: no usable context")));
            assert!(warning.contains("rebind manually"));
        } else {
            assert!(warning.is_empty());
        }
        let mut create = node(&format!("line-{line}"));
        create["item"]["sources"] = json!([source]);
        ws.ok(&["apply", "--preview"], Some(batch(0, vec![create])));
    }
    let whole = ws.run(&["anchor", "a.md"], None);
    assert!(whole.status.success() && whole.stderr.is_empty());
}

#[test]
fn serve_uses_global_workspace_and_version() {
    let version = Command::new(env!("CARGO_BIN_EXE_tkll"))
        .arg("--version")
        .output()
        .unwrap();
    assert!(version.status.success());
    assert_eq!(
        String::from_utf8(version.stdout).unwrap().trim(),
        concat!("tkll ", env!("CARGO_PKG_VERSION"))
    );

    let ws = Workspace(tempdir().unwrap());
    let explicit_graph = ws.0.path().join("outside.json");
    let graph_path = explicit_graph.to_str().unwrap();
    ws.ok(&["init", "--graph", graph_path], None);
    let find = ws.ok(&["find", "--graph", graph_path], None);
    assert_eq!(find["revision"], 0);
    assert!(!ws.0.path().join(".tekelili").exists());
    let usage = ws.run(&["serve", "--help"], None);
    assert!(usage.status.success());
    let help = String::from_utf8(usage.stdout).unwrap();
    for flag in ["--root", "--graph", "--port", "--no-open"] {
        assert!(help.contains(flag));
    }
}

#[test]
fn predicate_filters_cycles_and_undo_use_typed_identity() {
    let ws = Workspace::init();
    let graph = batch(
        0,
        vec![
            node("A"),
            node("B"),
            node("C"),
            link("ab", "A", "tkll:contains", "B"),
            link("cb", "C", "tkll:contains", "B"),
            link("literal", "A", "text:tkll:contains", "B"),
            link("mixed", "B", "text:tkll:contains", "C"),
            link("ordinary", "B", "包含", "A"),
            link("self", "A", "contains", "A"),
            link("vendor", "A", "text:vendor:reads", "C"),
            link("read", "A", "text:读取", "C"),
        ],
    );
    ws.ok(&["apply"], Some(graph));
    let stored: Value = serde_json::from_slice(&ws.snapshot()).unwrap();
    assert_eq!(stored["current"]["items"]["read"]["predicate"], "读取");
    let expand = |value| ws.ok(&["expand", "A", "--outgoing", "--relation", value], None);
    for (key, edge) in [
        ("tkll:contains", "ab"),
        ("text:tkll:contains", "literal"),
        ("text:vendor:reads", "vendor"),
        ("text:读取", "read"),
        ("读取", "read"),
    ] {
        let result = expand(key);
        let edges: Vec<_> = result["items"]
            .as_object()
            .unwrap()
            .iter()
            .filter_map(|(id, item)| (item["type"] == "relation").then_some(id.as_str()))
            .collect();
        assert_eq!(edges, [edge]);
    }
    assert_eq!(
        ws.ok(&["find", "vendor:reads"], None)["matches"],
        json!(["vendor"])
    );
    assert_eq!(
        ws.ok(&["find", "tkll:contains"], None)["matches"],
        json!(["ab", "cb", "literal", "mixed"])
    );
    for op in [
        link("cycle", "B", "tkll:contains", "A"),
        link("cycle", "A", "tkll:contains", "A"),
    ] {
        for args in [&["apply", "--preview"][..], &["apply"][..]] {
            ws.rejected(
                args,
                Some(batch(1, vec![op.clone()])),
                "cycle in tkll:contains",
            );
        }
    }
    let mut change = link("ab", "A", "text:tkll:contains", "B");
    change["op"] = json!("update");
    ws.ok(&["apply"], Some(batch(1, vec![change])));
    assert!(expand("tkll:contains")["items"].get("ab").is_none());
    let changed: Value = serde_json::from_slice(&ws.snapshot()).unwrap();
    assert_eq!(
        changed["previous"]["items"]["ab"]["predicate"],
        "tkll:contains"
    );
    assert_eq!(
        changed["current"]["items"]["ab"]["predicate"],
        "text:tkll:contains"
    );
    ws.ok(&["undo", "--base-revision", "2"], None);
    assert_eq!(ws.ok(&["find"], None)["items"], stored["current"]["items"]);
    assert_eq!(expand("tkll:contains")["items"]["ab"]["to"], "B");
}

#[test]
fn reject_unknown_and_malformed_predicates_at_every_entry_point() {
    let ws = Workspace::init();
    let path = ws.0.path().join(".tekelili/graph.json");
    ws.ok(&["apply"], Some(batch(0, vec![node("A"), node("B")])));
    let baseline = ws.snapshot();
    for (bad, hint) in [
        ("vendor:reads", "text:vendor:reads"),
        ("tkll:contain", "text:tkll:contain"),
        ("tkll:", "text:tkll:"),
        ("text:", "empty"),
        ("text:\u{3000}reads", "whitespace"),
    ] {
        let op = link("invalid", "A", bad, "B");
        for args in [&["apply", "--preview"][..], &["apply"][..]] {
            ws.rejected(args, Some(batch(1, vec![op.clone()])), hint);
        }
        ws.rejected(&["expand", "A", "--relation", bad], None, hint);
        for state in ["current", "previous"] {
            let mut stored: Value = serde_json::from_slice(&baseline).unwrap();
            stored[state]["items"] = stored["current"]["items"].clone();
            stored[state]["items"]["invalid"] = op["item"].clone();
            fs::write(&path, stored.to_string()).unwrap();
            ws.rejected(&["find"], None, hint);
            fs::write(&path, &baseline).unwrap();
        }
    }
}

#[test]
fn compact_queries_keep_positions_and_checks_but_only_full_sources_can_be_submitted() {
    let ws = Workspace::init();
    let file = ws.0.path().join("file");
    fs::write(&file, "before\nalpha\nbeta\nafter\n").unwrap();
    let first = ws.ok(&["anchor", "file", "2", "--columns", "1", "3"], None);
    let second = ws.ok(&["anchor", "file", "3"], None);
    let sources = json!([first, second]);
    let positions = json!([{"path":"file","start":2,"columns":[1,3]},{"path":"file","start":3}]);
    let note = json!({"op":"create","id":"sha256","item":{
        "type":"annotation","target":"sources","content":"sha256","origin":"test","sources":sources
    }});
    let change = batch(0, vec![node("sources"), note.clone()]);
    let preview = ws.ok(&["apply", "--preview"], Some(change.clone()));
    let full = ws.ok(
        &["apply", "--preview", "--full-digests"],
        Some(change.clone()),
    );
    assert_eq!(
        preview["preview"]["changes"][0]["after"]["sources"],
        positions
    );
    assert_eq!(full["preview"]["changes"][0]["after"]["sources"], sources);
    ws.ok(&["apply"], Some(change));
    assert_eq!(ws.ok(&["history"], None), preview["preview"]);
    assert_eq!(ws.ok(&["history", "--full-digests"], None), full["preview"]);
    assert_eq!(
        ws.ok(&["show", "sha256"], None)["items"]["sha256"],
        note["item"]
    );
    for args in [&["find", "--notes"][..], &["expand", "sources"][..]] {
        let compact = ws.ok(args, None);
        assert_eq!(compact["items"]["sha256"]["sources"], positions);
        let extended = ws.ok(&[args, &["--full-digests"]].concat(), None);
        assert_eq!(extended["items"]["sha256"], note["item"]);
    }
    for field in ["sha256", "file_sha256", "context_sha256"] {
        assert_eq!(first[field].as_str().unwrap().len(), 64);
        for invalid in [
            first[field].as_str().unwrap()[..12].to_owned(),
            "z".repeat(64),
        ] {
            let mut source = first.clone();
            source[field] = json!(invalid);
            let mut op = node("bad");
            op["item"]["sources"] = json!([source]);
            let mut input = batch(1, vec![node("extra")]);
            input["inputs"] = json!([source]);
            for args in [&["apply", "--preview"][..], &["apply"][..]] {
                ws.rejected(
                    args,
                    Some(batch(1, vec![op.clone()])),
                    "invalid source digest",
                );
                ws.rejected(args, Some(input.clone()), "invalid source digest");
            }
        }
    }
    let mut incomplete = batch(1, vec![node("incomplete")]);
    incomplete["inputs"] = positions;
    ws.rejected(&["apply"], Some(incomplete), "sha256");
    fs::write(&file, "other\nalpha\nbeta\nafter\n").unwrap();
    let normal = ws.ok(&["status", "sha256"], None);
    let full = ws.ok(&["status", "sha256", "--candidates"], None);
    let notes = ws.ok(&["find", "--notes"], None);
    for (index, warning) in ["context_changed", "file_changed"].into_iter().enumerate() {
        let review = &full["checks"][index];
        assert_eq!(review["sourceIndex"], index);
        assert_eq!(review["source"], sources[index]);
        for check in [
            &normal["checks"][index],
            &notes["noteChecks"]["sha256"][index],
            review,
        ] {
            assert_eq!(check["matches"], true);
            assert_eq!(check["fileMatches"], false);
            assert_eq!(check["warningCode"], warning);
            assert_eq!(check["at"], review["at"]);
            assert_eq!(check["warning"], review["warning"]);
        }
    }
    assert!(
        !normal
            .to_string()
            .contains(first["sha256"].as_str().unwrap())
    );
}

fn journaled_workspace() -> Workspace {
    let ws = Workspace(tempdir().unwrap());
    ws.ok(&["init", "--history-limit", "4"], None);
    ws
}

#[test]
fn existing_graph_can_opt_in_and_trim_history_without_silently_losing_coverage() {
    let ws = Workspace::init();
    ws.ok(&["apply"], Some(batch(0, vec![node("A")])));
    fs::write(ws.0.path().join("source"), "before\nvalue\nafter\n").unwrap();
    let source = ws.ok(&["anchor", "source", "2"], None);
    let mut create = node("B");
    create["item"]["sources"] = json!([source]);
    let second = batch(1, vec![create]);
    for limit in ["0", "65"] {
        ws.rejected(
            &["apply", "--history-limit", limit],
            Some(second.clone()),
            "history limit",
        );
    }
    let before = ws.snapshot();
    let preview = ws.ok(
        &["apply", "--preview", "--history-limit", "3"],
        Some(second.clone()),
    );
    assert_eq!(preview["historyLimit"], 3);
    assert_eq!(ws.snapshot(), before);
    ws.ok(&["apply", "--history-limit", "3"], Some(second));
    let all = ws.ok(&["history", "--since", "0"], None);
    assert_eq!(all["complete"], true);
    assert_eq!(all["entries"][0]["revision"], 1);

    ws.ok(
        &["apply"],
        Some(batch(2, vec![json!({"op":"delete","id":"B"})])),
    );
    ws.ok(&["apply"], Some(batch(3, vec![node("C")])));
    let partial = ws.ok(&["history", "--since", "0"], None);
    assert_eq!(partial["historyLimit"], 3);
    assert_eq!(partial["complete"], false);
    let full = ws.ok(&["history", "--since", "1", "--full-digests"], None);
    assert_eq!(full["complete"], true);
    assert_eq!(full["baseToken"], partial["baseToken"]);
    for (i, side) in [(0, "after"), (1, "before")] {
        assert_eq!(
            partial["entries"][i]["changes"][0][side]["sources"],
            json!([{"path":"source","start":2}])
        );
        assert_eq!(
            full["entries"][i]["changes"][0][side]["sources"],
            json!([source])
        );
    }
    assert_eq!(partial["entries"][2], ws.ok(&["history"], None));
    let current = ws.ok(&["history", "--since", "4"], None);
    assert_eq!(current["complete"], true);
    assert_eq!(current["entries"], json!([]));
    ws.rejected(&["history", "--since", "5"], None, "ahead of current");
    ws.rejected(
        &["undo", "--base-revision", "4", "--revision", "1"],
        None,
        "not in retained history",
    );

    ws.ok(
        &["apply", "--history-limit", "1"],
        Some(batch(4, vec![node("D")])),
    );
    let latest = ws.ok(&["history", "--since", "3"], None);
    assert_eq!(latest["complete"], false);
    assert_eq!(latest["entries"], json!([ws.ok(&["history"], None)]));
    let stored: Value = serde_json::from_slice(&ws.snapshot()).unwrap();
    assert!(stored.get("journal").is_none());
}

#[test]
fn selective_undo_and_restore_preserve_other_writers_and_retire_removed_ids() {
    let ws = journaled_workspace();
    ws.ok(&["apply"], Some(batch(0, vec![node("old")])));
    ws.ok(
        &["apply"],
        Some(batch(
            1,
            vec![json!({"op":"delete","id":"old"}), node("new")],
        )),
    );
    let mut other = batch(2, vec![node("other")]);
    other["author"] = json!("agent-b");
    ws.ok(&["apply"], Some(other));
    let before = ws.ok(&["find"], None);
    let disk = ws.snapshot();
    let args = [
        "undo",
        "--base-revision",
        "3",
        "--revision",
        "2",
        "--author",
        "owner",
    ];
    let preview = ws.ok(&[&args[..], &["--preview"]].concat(), None);
    assert_eq!(ws.snapshot(), disk);
    assert_eq!(preview["revision"], 3);
    assert_eq!(preview["preview"]["reverts"], 2);
    let token = preview["baseToken"].as_str().unwrap();
    let receipt = ws.ok(&[&args[..], &["--base-token", token]].concat(), None);
    assert_eq!(receipt, json!({"revision":4,"author":"owner"}));
    assert_eq!(ws.ok(&["history"], None), preview["preview"]);
    assert_eq!(ws.ok(&["find"], None)["matches"], json!(["old", "other"]));
    ws.rejected(&["apply"], Some(batch(4, vec![node("new")])), "retired");

    ws.ok(&["apply"], Some(batch(4, vec![node("later")])));
    ws.ok(&["undo", "--base-revision", "5", "--revision", "4"], None);
    let restored = ws.ok(&["find"], None);
    assert_eq!(restored["revision"], 6);
    assert_eq!(restored["matches"], json!(["later", "new", "other"]));
    assert_eq!(restored["items"]["new"], before["items"]["new"]);
    assert_eq!(ws.ok(&["history"], None)["reverts"], 4);
    ws.rejected(&["apply"], Some(batch(6, vec![node("old")])), "retired");
}

#[test]
fn undo_checks_intervening_edits_even_when_the_value_was_restored() {
    let ws = journaled_workspace();
    ws.ok(&["apply"], Some(batch(0, vec![node("A")])));
    for (rev, name) in [(1, "renamed"), (2, "A")] {
        let op = json!({"op":"update","id":"A","item":{"type":"abstraction","name":name}});
        ws.ok(&["apply"], Some(batch(rev, vec![op])));
    }
    ws.ok(&["apply"], Some(batch(3, vec![node("B")])));
    ws.rejected(
        &["undo", "--base-revision", "4", "--revision", "1"],
        None,
        "A was also modified at revision 3",
    );
}

#[test]
fn undo_cannot_orphan_a_later_reference() {
    let ws = journaled_workspace();
    ws.ok(&["apply"], Some(batch(0, vec![node("A"), node("B")])));
    ws.ok(
        &["apply"],
        Some(batch(1, vec![link("ab", "A", "uses", "B")])),
    );
    let args = ["undo", "--base-revision", "2", "--revision", "1"];
    ws.rejected(
        &[&args[..], &["--preview"]].concat(),
        None,
        "unknown endpoint",
    );
    ws.rejected(&args, None, "unknown endpoint");
}

#[test]
fn token_detects_same_revision_replacement_even_when_only_history_changes() {
    let ws = journaled_workspace();
    ws.ok(&["apply"], Some(batch(0, vec![node("A")])));
    ws.ok(&["apply"], Some(batch(1, vec![node("B")])));
    let edit = batch(2, vec![node("C")]);
    let preview = ws.ok(&["apply", "--preview"], Some(edit.clone()));
    let token = preview["baseToken"].as_str().unwrap();
    assert_eq!(ws.ok(&["show", "A"], None)["baseToken"], token);
    let path = ws.0.path().join(".tekelili/graph.json");
    let mut stored: Value = serde_json::from_slice(&ws.snapshot()).unwrap();
    fs::write(&path, stored.to_string()).unwrap();
    assert_eq!(
        ws.ok(&["history", "--since", "0"], None)["baseToken"],
        token
    );
    stored["journal"]["earlier"][0]["author"] = json!("another-writer");
    fs::write(&path, stored.to_string()).unwrap();
    ws.rejected(
        &["apply", "--base-token", token],
        Some(edit.clone()),
        "graph replaced",
    );
    ws.rejected(
        &["undo", "--base-revision", "2", "--base-token", token],
        None,
        "graph replaced",
    );
    let current = ws.ok(&["show", "A"], None);
    assert_ne!(current["baseToken"], token);
    ws.ok(
        &[
            "apply",
            "--base-token",
            current["baseToken"].as_str().unwrap(),
        ],
        Some(edit),
    );
}

#[test]
fn inconsistent_retained_history_blocks_writes() {
    let ws = journaled_workspace();
    for (rev, id) in [(0, "A"), (1, "B"), (2, "C")] {
        ws.ok(&["apply"], Some(batch(rev, vec![node(id)])));
    }
    let path = ws.0.path().join(".tekelili/graph.json");
    let mut stored: Value = serde_json::from_slice(&ws.snapshot()).unwrap();
    stored["journal"]["earlier"][1]["changes"][0]["after"]["name"] = json!("tampered");
    fs::write(&path, stored.to_string()).unwrap();
    ws.rejected(
        &["apply"],
        Some(batch(3, vec![node("D")])),
        "inconsistent history",
    );
    ws.rejected(
        &["undo", "--base-revision", "3"],
        None,
        "inconsistent history",
    );
}
