use std::{fs, sync::Barrier, thread};
use tekelili::{Batch, Body, Error, Item, Operation, Source, Workspace};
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
