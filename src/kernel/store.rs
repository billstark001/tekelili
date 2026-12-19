use super::{
    Body, Error, Item, Source, Workspace, error::Result, model::Graph, source::check_inputs,
};
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeSet,
    fs::{self, File, OpenOptions},
    io::{self, Write},
    path::{Path, PathBuf},
};
use tempfile::NamedTempFile;

#[derive(Debug, Serialize, Deserialize, Default, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct Store {
    pub current: Graph,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    previous: Option<Graph>,
    #[serde(default)]
    author: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct Batch {
    pub base_revision: u64,
    pub author: String,
    #[serde(default)]
    pub inputs: Vec<Source>,
    pub operations: Vec<Operation>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub enum Operation {
    Create { id: String, item: Item },
    Update { id: String, item: Item },
    Delete { id: String },
}

#[derive(Debug, Serialize)]
pub struct Commit {
    pub revision: u64,
    pub author: String,
}

#[derive(Debug, Serialize)]
pub struct Preview {
    pub revision: u64,
    pub preview: History,
}

#[derive(Debug, Serialize)]
pub struct Change {
    pub id: String,
    pub before: Option<Item>,
    pub after: Option<Item>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct History {
    pub revision: u64,
    pub previous: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub author: Option<String>,
    pub changes: Vec<Change>,
    pub unchanged_references: Vec<String>,
}

pub(super) fn read(path: &Path) -> Result<Store> {
    let file = File::open(path).map_err(|e| match e.kind() {
        io::ErrorKind::NotFound => Error::MissingGraph(path.to_owned()),
        _ => e.into(),
    })?;
    let data: Store = serde_json::from_reader(io::BufReader::new(file))?;
    data.current.validate()?;
    if let Some(previous) = &data.previous {
        previous.validate()?;
    }
    Ok(data)
}

impl Store {
    pub fn history(&self) -> History {
        let mut history = History {
            revision: self.current.revision,
            previous: self.previous.as_ref().map(|g| g.revision),
            author: self.previous.as_ref().map(|_| self.author.clone()),
            changes: Vec::new(),
            unchanged_references: Vec::new(),
        };
        let Some(before) = &self.previous else {
            return history;
        };
        let changed: BTreeSet<_> = before
            .items
            .keys()
            .chain(self.current.items.keys())
            .filter(|id| before.items.get(*id) != self.current.items.get(*id))
            .collect();
        history.changes = changed
            .iter()
            .map(|&id| Change {
                id: id.clone(),
                before: before.items.get(id).cloned(),
                after: self.current.items.get(id).cloned(),
            })
            .collect();
        for (id, item) in &self.current.items {
            let affected = match &item.body {
                Body::Relation { from, to, .. } => changed.contains(from) || changed.contains(to),
                Body::Annotation { target, .. } | Body::Placement { target, .. } => {
                    changed.contains(target)
                }
                Body::Abstraction { .. } => false,
            };
            if affected && !changed.contains(id) {
                history.unchanged_references.push(id.clone());
            }
        }
        history
    }
}

fn edit(data: &Store, batch: Batch) -> Result<(Graph, Vec<Source>)> {
    let mut next = data.current.clone();
    let mut checks = batch.inputs;
    ensure!(!batch.operations.is_empty(), "empty batch");
    for operation in batch.operations {
        let (id, item, mut retained) = match operation {
            Operation::Create { id, item } => {
                ensure!(
                    !next.items.contains_key(&id) && !next.retired.contains(&id),
                    "duplicate or retired id {id}"
                );
                (id, item, Vec::new())
            }
            Operation::Update { id, item } => {
                let old = next
                    .items
                    .remove(&id)
                    .ok_or_else(|| Error::Invalid(format!("unknown id {id}")))?;
                ensure!(
                    std::mem::discriminant(&old.body) == std::mem::discriminant(&item.body),
                    "{id}: cannot change type"
                );
                // Only a source-only edit may carry forward stale evidence.
                let retained = if old.body == item.body {
                    old.sources
                } else {
                    Vec::new()
                };
                (id, item, retained)
            }
            Operation::Delete { id } => {
                ensure!(next.items.remove(&id).is_some(), "unknown id {id}");
                ensure!(
                    data.current.items.contains_key(&id),
                    "{id}: cannot delete a newly created id in the same batch"
                );
                next.retired.insert(id);
                continue;
            }
        };
        for source in &item.sources {
            // Consume each old entry once. A duplicate is a new input.
            if let Some(i) = retained.iter().position(|s| s == source) {
                retained.swap_remove(i);
                continue;
            }
            checks.push(source.clone());
        }
        next.items.insert(id, item);
    }
    // A no-op would discard the only undo snapshot.
    ensure!(next.items != data.current.items, "batch makes no changes");
    Ok((next, checks))
}

fn publish(workspace: &Workspace, data: &Store, inputs: &[Source]) -> Result<()> {
    let path = workspace.graph_path();
    let mut tmp = NamedTempFile::new_in(path.parent().unwrap())?;
    {
        let mut writer = io::BufWriter::new(&mut tmp);
        serde_json::to_writer_pretty(&mut writer, data)?;
        writeln!(writer)?;
        writer.flush()?;
    }
    tmp.as_file().sync_all()?;
    persist(
        workspace,
        tmp,
        data.current.revision == 0,
        inputs,
        #[cfg(windows)]
        std::thread::sleep,
    )
}

#[cfg(windows)]
fn sharing_conflict(error: &io::Error, create: bool) -> bool {
    use windows_sys::Win32::Foundation::{ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION};

    // A source check briefly pins the parent directory. MoveFileExW can
    // also report ACCESS_DENIED when a reader still has the old graph open.
    match error.raw_os_error().map(|code| code as u32) {
        Some(ERROR_SHARING_VIOLATION) => true,
        Some(ERROR_ACCESS_DENIED) => !create,
        _ => false,
    }
}

fn persist(
    workspace: &Workspace,
    tmp: NamedTempFile,
    create: bool,
    inputs: &[Source],
    #[cfg(windows)] mut wait: impl FnMut(std::time::Duration),
) -> Result<()> {
    let path = workspace.graph_path();
    let install = |file: NamedTempFile| {
        // Even a retry must not replace a dangling symlink or a racing file.
        if create {
            file.persist_noclobber(path)
        } else {
            file.persist(path)
        }
    };
    check_inputs(workspace, inputs)?;

    // Keep the writer lock and the synced file. Only retry the failed
    // rename, never the transaction. Inputs can change while we wait.
    #[cfg(windows)]
    let mut tmp = tmp;
    #[cfg(windows)]
    for ms in [1, 2, 4, 8, 16, 32] {
        match install(tmp) {
            Ok(_) => return Ok(()),
            Err(e) if sharing_conflict(&e.error, create) => tmp = e.file,
            Err(e) => return Err(e.error.into()),
        }
        wait(std::time::Duration::from_millis(ms));
        check_inputs(workspace, inputs)?;
    }
    install(tmp).map_err(|e| e.error)?;
    Ok(())
}

pub(super) fn lock_path(path: &Path) -> PathBuf {
    path.with_file_name(format!(
        ".{}.lock",
        path.file_name().unwrap().to_string_lossy()
    ))
}

fn lock(workspace: &Workspace) -> Result<File> {
    // The graph itself is atomically replaced, so lock a stable sibling.
    let file = OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(workspace.lock_path())?;
    file.lock()?;
    Ok(file)
}

pub(super) fn init(workspace: &Workspace) -> Result<()> {
    let path = workspace.graph_path();
    fs::create_dir_all(path.parent().unwrap())?;
    let _lock = lock(workspace)?;
    ensure!(!path.try_exists()?, "graph already exists");
    publish(workspace, &Store::default(), &[])
}

// A preview and a commit always prepare independently. Neither can reuse
// another call's validation or skip the disk read under the cross-process lock.
pub(super) struct Transaction<'a> {
    workspace: &'a Workspace,
    _lock: File,
    next: Store,
    inputs: Vec<Source>,
}

impl<'a> Transaction<'a> {
    pub fn prepare(
        workspace: &'a Workspace,
        expected: Option<&Store>,
        batch: Batch,
    ) -> Result<Self> {
        ensure!(!batch.author.trim().is_empty(), "missing author");
        Self::begin(
            workspace,
            expected,
            batch.base_revision,
            batch.author.clone(),
            |data| edit(data, batch),
        )
    }

    pub fn restore(workspace: &'a Workspace, expected: Option<&Store>, base: u64) -> Result<Self> {
        Self::begin(workspace, expected, base, "undo".into(), |data| {
            let mut back = data
                .previous
                .take()
                .ok_or_else(|| Error::Invalid("no previous revision".into()))?;
            back.retired.extend(
                data.current
                    .items
                    .keys()
                    .chain(data.current.retired.iter())
                    .filter(|id| !back.items.contains_key(*id))
                    .cloned(),
            );
            Ok((back, vec![]))
        })
    }

    fn begin(
        workspace: &'a Workspace,
        expected: Option<&Store>,
        base: u64,
        author: String,
        transform: impl FnOnce(&mut Store) -> Result<(Graph, Vec<Source>)>,
    ) -> Result<Self> {
        let lock = lock(workspace)?;
        let mut data = read(workspace.graph_path())?;
        if base != data.current.revision {
            return Err(Error::RevisionConflict {
                expected: base,
                current: data.current.revision,
            });
        }
        if expected.is_some_and(|observed| observed != &data) {
            return Err(Error::Replaced(base));
        }
        let (mut current, inputs) = transform(&mut data)?;
        current.revision = base
            .checked_add(1)
            .ok_or_else(|| Error::Invalid("revision overflow".into()))?;
        current.validate()?;
        Ok(Self {
            workspace,
            _lock: lock,
            inputs,
            next: Store {
                current,
                author,
                previous: Some(data.current),
            },
        })
    }

    pub fn preview(self) -> Result<Preview> {
        check_inputs(self.workspace, &self.inputs)?;
        Ok(Preview {
            revision: self.next.current.revision - 1,
            preview: self.next.history(),
        })
    }

    pub fn commit(self) -> Result<Commit> {
        publish(self.workspace, &self.next, &self.inputs)?;
        Ok(Commit {
            revision: self.next.current.revision,
            author: self.next.author,
        })
    }
}

#[cfg(all(test, windows))]
mod windows_tests;
