use std::{fs, sync::Barrier, thread};
use tekelili::{
    Batch, Body, BuiltinPredicate, Error, Item, Operation, Predicate, Source, Workspace,
};
use tempfile::tempdir;

fn create(id: &str, revision: u64) -> Batch {
    Batch {
        base_revision: revision,
        author: id.into(),
        operations: vec![Operation::Create {
            id: id.into(),
            item: Item {
                body: Body::Abstraction {
                    name: id.into(),
                    description: String::new(),
                },
                sources: vec![],
            },
        }],
        inputs: vec![],
    }
}

#[test]
fn snapshot_and_direct_writers_share_the_lock_and_only_one_wins() {
    let root = tempdir().unwrap();
    let ws = Workspace::open(root.path(), None).unwrap();
    ws.init().unwrap();
    let snapshot = ws.snapshot().unwrap();
    let gate = Barrier::new(2);
    let (a, b) = thread::scope(|scope| {
        let writer = scope.spawn(|| {
            gate.wait();
            ws.apply(create("first", 0))
        });
        gate.wait();
        (writer.join().unwrap(), snapshot.apply(create("second", 0)))
    });
    let (winner, err) = match (a, b) {
        (Ok(commit), Err(err)) | (Err(err), Ok(commit)) => (commit.author, err),
        _ => panic!("expected exactly one successful publication"),
    };
    assert!(matches!(
        err,
        Error::RevisionConflict {
            expected: 0,
            current: 1
        }
    ));
    // The old snapshot stays readable, even after another writer commits.
    assert!(snapshot.items().is_empty());
    assert!(snapshot.history().previous.is_none());
    let after = ws.snapshot().unwrap();
    assert_eq!(after.revision(), 1);
    assert_eq!(after.history().author.as_ref(), Some(&winner));
    assert!(after.items().contains_key(&winner));
    assert!(matches!(
        snapshot.undo(1),
        Err(Error::RevisionConflict { .. })
    ));
}

#[test]
fn same_revision_replacement_invalidates_preview_apply_and_undo_even_if_only_history_changed() {
    let root = tempdir().unwrap();
    let ws = Workspace::open(root.path(), None).unwrap();
    ws.init().unwrap();
    ws.apply(create("one", 0)).unwrap();
    let observed = ws.snapshot().unwrap();
    let pending = || create("two", 1);
    observed.preview(pending()).unwrap();

    let mut store: serde_json::Value =
        serde_json::from_slice(&fs::read(ws.graph_path()).unwrap()).unwrap();
    store["previous"]["items"]["other"] =
        serde_json::json!({"type":"abstraction", "name":"another branch"});
    let bytes = serde_json::to_vec(&store).unwrap();
    fs::write(ws.graph_path(), &bytes).unwrap();
    let fresh = ws.snapshot().unwrap();
    assert_eq!(fresh.items(), observed.items());
    assert!(!observed.same_graph(&fresh));
    assert!(matches!(
        observed.preview(pending()),
        Err(Error::Replaced(1))
    ));
    assert!(matches!(observed.apply(pending()), Err(Error::Replaced(1))));
    assert!(matches!(observed.undo(1), Err(Error::Replaced(1))));
    assert_eq!(fs::read(ws.graph_path()).unwrap(), bytes);
    assert_eq!(fresh.apply(pending()).unwrap().revision, 2);
}

#[test]
fn snapshot_rechecks_working_files_and_commit_rejects_changed_input() {
    let root = tempdir().unwrap();
    let ws = Workspace::open(root.path(), None).unwrap();
    ws.init().unwrap();
    let original = "first\r\n列名 old\r\nlast\r\n";
    let path = root.path().join("field.sql");
    fs::write(&path, original).unwrap();
    let source = ws
        .anchor("field.sql".into(), Some(2), None, Some([4, 6]))
        .unwrap();
    assert_eq!(source.capture_bytes(original.as_bytes()).unwrap(), source);
    let mut first = create("query", 0);
    let Operation::Create { item, .. } = &mut first.operations[0] else {
        unreachable!()
    };
    item.sources.push(source.clone());
    ws.apply(first).unwrap();
    let snapshot = ws.snapshot().unwrap();
    assert!(snapshot.checks()[0].evidence.matches);
    let pending = || Batch {
        inputs: vec![source.clone()],
        ..create("second", 1)
    };
    snapshot.preview(pending()).unwrap();
    fs::write(path, "first\r\n列名 new\r\nlast\r\n").unwrap();
    assert!(!snapshot.checks()[0].evidence.matches);
    assert!(matches!(
        snapshot.apply(pending()),
        Err(Error::InputChanged { .. })
    ));
    assert!(snapshot.same_graph(&ws.snapshot().unwrap()));

    // A malformed external request must never reach the byte slicer.
    let invalid = Source {
        start: Some(0),
        ..source
    };
    assert!(invalid.capture_bytes(original.as_bytes()).is_err());
}

#[test]
fn typed_edits_cannot_publish_nonfinite_placement_coordinates() {
    let root = tempdir().unwrap();
    let ws = Workspace::open(root.path(), None).unwrap();
    ws.init().unwrap();
    let mut batch = create("card", 0);
    batch.operations.push(Operation::Create {
        id: "pos".into(),
        item: Item {
            body: Body::Placement {
                target: "card".into(),
                primary: true,
                center: [0., f64::NAN],
                level: 0,
                size: [1., 1.],
            },
            sources: vec![],
        },
    });
    assert!(matches!(ws.apply(batch), Err(Error::Invalid(_))));
    assert_eq!(ws.snapshot().unwrap().revision(), 0);
}

#[test]
fn predicate_identity_is_lossless_under_the_pinned_identifier_rules() {
    use Predicate::{Builtin, Text};
    let builtin = Builtin(BuiltinPredicate::Contains);
    for (input, decoded, canonical) in [
        ("tkll:contains", builtin.clone(), "tkll:contains"),
        ("包含", Text("包含".into()), "包含"),
        ("contains", Text("contains".into()), "contains"),
        ("调用", Text("调用".into()), "调用"),
        ("text:调用", Text("调用".into()), "调用"),
        (
            "text:tkll:contains",
            Text("tkll:contains".into()),
            "text:tkll:contains",
        ),
        (
            "text:text:tkll:contains",
            Text("text:tkll:contains".into()),
            "text:text:tkll:contains",
        ),
        (
            "text:vendor:reads",
            Text("vendor:reads".into()),
            "text:vendor:reads",
        ),
        ("text:text:", Text("text:".into()), "text:text:"),
        ("1a:b", Text("1a:b".into()), "1a:b"),
        ("a-b:c", Text("a-b:c".into()), "a-b:c"),
        ("读取：值", Text("读取：值".into()), "读取：值"),
        (r"\u0061:b", Text(r"\u0061:b".into()), r"\u0061:b"),
    ] {
        let parsed = input.parse::<Predicate>().unwrap();
        assert_eq!(parsed, decoded);
        assert_eq!(parsed.to_string(), canonical);
        let wire = serde_json::to_value(&parsed).unwrap();
        assert_eq!(wire, canonical);
        assert_eq!(serde_json::from_value::<Predicate>(wire).unwrap(), decoded);
    }
    assert_ne!(builtin, Text("tkll:contains".into()));
    for namespace in [
        "vendor",
        "$a1",
        "_x",
        "class",
        "领域",
        "TKLL",
        "$",
        "_",
        "a$b",
        "a\u{200C}b",
        "a\u{200D}b",
        "a・",
        "a･",
        "e\u{301}",
        "é",
        "\u{309B}",  // ID_Start but not XID_Start
        "\u{11DB0}", // Tolong Siki, added in Unicode 17
    ] {
        let literal = format!("{namespace}:reads");
        assert!(literal.parse::<Predicate>().is_err(), "{literal}");
        let encoded = format!("text:{literal}");
        let free = encoded.parse::<Predicate>().unwrap();
        assert_eq!(free, Text(literal));
        assert_eq!(free.to_string(), encoded);
    }
    for invalid in [
        "",
        " ",
        " calls",
        "calls\t",
        "tkll:",
        "tkll:contain",
        "text:",
        "text:\u{3000}调用",
        "text:读取 ",
        "text:\n",
    ] {
        assert!(invalid.parse::<Predicate>().is_err(), "{invalid:?}");
    }
    assert!(serde_json::from_str::<Predicate>(r#""text:\u0020reads""#).is_err());
    assert!(serde_json::from_str::<Predicate>(r#""\u0061:b""#).is_err());
    assert!(serde_json::to_string(&Text(" invalid".into())).is_err());
}

#[cfg(windows)]
#[test]
fn windows_sources_are_portable_and_do_not_alias_private_files() {
    let dir = tempdir().unwrap();
    let ws = Workspace::open(dir.path(), None).unwrap();
    ws.init().unwrap();
    fs::create_dir(dir.path().join("示例 dir")).unwrap();
    let file = dir.path().join("示例 dir/x.txt");
    fs::write(&file, "一\r\n二\r\n").unwrap();
    let anchor = |name: &str| ws.anchor(name.into(), None, None, None);
    assert_eq!(anchor(r".\示例 dir\x.txt").unwrap().path, "示例 dir/x.txt");
    assert_eq!(
        anchor("示例 dir/x.txt").unwrap(),
        anchor(r"示例 dir\x.txt").unwrap()
    );
    for path in [
        r".TEKELILI\graph.json",
        r"示例 dir\x.txt:stream",
        r"示例 dir\..\x.txt",
        "C:relative",
    ] {
        assert!(anchor(path).is_err(), "{path}");
    }
    fs::hard_link(&file, dir.path().join("alias")).unwrap();
    assert!(anchor("alias").is_err());
}
