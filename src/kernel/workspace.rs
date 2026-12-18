use super::{
    Batch, Commit, Error, Item, Preview, Source,
    error::Result,
    store::{self, History, Store, Transaction},
};
use std::{
    collections::BTreeMap,
    fs, io,
    path::{Path, PathBuf},
};

/// A workspace owns the paths, never a lock or a cached version of a file.
#[derive(Clone, Debug)]
pub struct Workspace {
    root: PathBuf,
    graph: PathBuf,
}

/// A consistent read of the current graph and its single undo point. Source
/// files remain external inputs, checked afresh when requested or committed.
#[derive(Debug)]
pub struct Snapshot {
    pub(super) workspace: Workspace,
    pub(super) data: Store,
}

impl Workspace {
    /// An explicit graph path is relative to the caller's working directory.
    pub fn open(root: impl AsRef<Path>, graph: Option<PathBuf>) -> Result<Self> {
        let root = fs::canonicalize(root)?;
        ensure!(root.is_dir(), "expected workspace directory");
        let path = graph.unwrap_or_else(|| root.join(".tekelili/graph.json"));
        ensure!(
            path.file_name().is_some() && !path.is_dir(),
            "expected graph file path"
        );
        let graph = match path.canonicalize() {
            Ok(existing) => existing,
            Err(e) if e.kind() == io::ErrorKind::NotFound => std::path::absolute(path)?,
            Err(e) => return Err(e.into()),
        };
        Ok(Self { root, graph })
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    pub fn graph_path(&self) -> &Path {
        &self.graph
    }

    pub fn lock_path(&self) -> PathBuf {
        store::lock_path(&self.graph)
    }

    pub fn init(&self) -> Result<()> {
        store::init(self)
    }

    pub fn snapshot(&self) -> Result<Snapshot> {
        Ok(Snapshot {
            workspace: self.clone(),
            data: store::read(&self.graph)?,
        })
    }

    pub fn anchor(
        &self,
        path: String,
        start: Option<usize>,
        end: Option<usize>,
        columns: Option<[usize; 2]>,
    ) -> Result<Source> {
        // Keep references portable when a user pastes a native Windows path.
        #[cfg(windows)]
        let path = path.replace('\\', "/").trim_start_matches("./").to_owned();
        Source {
            path,
            start,
            end,
            columns,
            ..Source::default()
        }
        .capture(self)
    }

    pub fn preview(&self, batch: Batch) -> Result<Preview> {
        Transaction::prepare(self, None, batch)?.preview()
    }

    pub fn apply(&self, batch: Batch) -> Result<Commit> {
        Transaction::prepare(self, None, batch)?.commit()
    }

    pub fn undo(&self, base_revision: u64) -> Result<Commit> {
        Transaction::restore(self, None, base_revision)?.commit()
    }
}

impl Snapshot {
    pub fn revision(&self) -> u64 {
        self.data.current.revision
    }

    pub fn items(&self) -> &BTreeMap<String, Item> {
        &self.data.current.items
    }

    pub fn source(&self, id: &str, index: usize) -> Option<&Source> {
        self.items().get(id)?.sources.get(index)
    }

    pub fn history(&self) -> History {
        self.data.history()
    }

    /// The contents can differ even at the same revision, e.g. a branch switch.
    pub fn same_graph(&self, other: &Snapshot) -> bool {
        self.data == other.data
    }

    // Snapshot-bound edits additionally compare the observed graph under the
    // same lock as the revision check, including the exact undo point.
    pub fn preview(&self, batch: Batch) -> Result<Preview> {
        self.check_base(batch.base_revision)?;
        Transaction::prepare(&self.workspace, Some(&self.data), batch)?.preview()
    }

    pub fn apply(&self, batch: Batch) -> Result<Commit> {
        self.check_base(batch.base_revision)?;
        Transaction::prepare(&self.workspace, Some(&self.data), batch)?.commit()
    }

    pub fn undo(&self, base_revision: u64) -> Result<Commit> {
        self.check_base(base_revision)?;
        Transaction::restore(&self.workspace, Some(&self.data), base_revision)?.commit()
    }

    fn check_base(&self, expected: u64) -> Result<()> {
        if expected != self.revision() {
            return Err(Error::RevisionConflict {
                expected,
                current: self.revision(),
            });
        }
        Ok(())
    }
}
