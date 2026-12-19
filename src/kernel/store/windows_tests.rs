use super::*;
use std::os::windows::fs::OpenOptionsExt;
use windows_sys::Win32::Storage::FileSystem::{
    FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_READ,
};

// Match the directory handle held during a Windows source check. Release
// the handle in the backoff callback so no test depends on thread timing.
fn pin_directory(ws: &Workspace) -> File {
    OpenOptions::new()
        .read(true)
        .share_mode(FILE_SHARE_READ)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS)
        .open(ws.root())
        .unwrap()
}

fn fixture() -> (tempfile::TempDir, Workspace, NamedTempFile) {
    let root = tempfile::tempdir().unwrap();
    let ws = Workspace::open(root.path(), Some(root.path().join("my graph.json"))).unwrap();
    let mut tmp = NamedTempFile::new_in(ws.root()).unwrap();
    tmp.write_all(b"new").unwrap();
    tmp.as_file().sync_all().unwrap();
    (root, ws, tmp)
}

#[test]
fn replacement_recovers_from_a_source_check_or_a_graph_reader() {
    for directory in [true, false] {
        let (_root, ws, tmp) = fixture();
        let path = ws.graph_path();
        fs::write(path, b"old").unwrap();
        let mut reader = Some(if directory {
            pin_directory(&ws)
        } else {
            File::open(path).unwrap()
        });
        persist(&ws, tmp, false, &[], |_| {
            assert_eq!(fs::read(path).unwrap(), b"old");
            drop(reader.take().unwrap());
        })
        .unwrap();
        assert!(reader.is_none());
        assert_eq!(fs::read(path).unwrap(), b"new");
    }
}

#[test]
fn persistent_conflict_returns_the_os_error_and_discards_the_temporary_file() {
    let (_root, ws, tmp) = fixture();
    let staged = tmp.path().to_owned();
    fs::write(ws.graph_path(), b"old").unwrap();
    let mut waits = 0;
    let reader = pin_directory(&ws);
    let err = persist(&ws, tmp, false, &[], |_| {
        waits += 1;
        assert!(waits <= 6);
    })
    .unwrap_err();
    drop(reader);
    assert!(waits > 0);
    assert!(matches!(err, Error::Storage(e) if e.raw_os_error() == Some(32)));
    assert_eq!(fs::read(ws.graph_path()).unwrap(), b"old");
    assert!(!staged.try_exists().unwrap());
}

#[test]
fn an_input_changed_during_backoff_prevents_publication() {
    let (_root, ws, tmp) = fixture();
    fs::write(ws.graph_path(), b"old").unwrap();
    let file = ws.root().join("source.md");
    fs::write(&file, b"before").unwrap();
    let input = ws.anchor("source.md".into(), None, None, None).unwrap();
    let mut reader = Some(pin_directory(&ws));
    let err = persist(&ws, tmp, false, &[input], |_| {
        drop(reader.take().unwrap());
        fs::write(&file, b"after").unwrap();
    })
    .unwrap_err();
    assert!(matches!(err, Error::InputChanged { .. }));
    assert_eq!(fs::read(ws.graph_path()).unwrap(), b"old");
}

#[test]
fn initialization_never_overwrites_a_file_created_during_backoff() {
    let (_root, ws, tmp) = fixture();
    let mut reader = Some(pin_directory(&ws));
    let err = persist(&ws, tmp, true, &[], |_| {
        drop(reader.take().unwrap());
        fs::write(ws.graph_path(), b"other").unwrap();
    })
    .unwrap_err();
    assert!(matches!(err, Error::Storage(e) if e.kind() == io::ErrorKind::AlreadyExists));
    assert_eq!(fs::read(ws.graph_path()).unwrap(), b"other");
}
