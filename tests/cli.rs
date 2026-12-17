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
            link("ab", "A", "包含", "B"),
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
        (link("ba", "B", "包含", "A"), "cycle"),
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
