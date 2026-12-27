use super::{
    Batch, Commit, Error, HistoryRange, Item, Preview, Source, Undo,
    error::Result,
    store::{self, History, Store, Transaction},
};
use sha2::{Digest, Sha256};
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

/// A consistent read of the current graph and its retained history. Source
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
        self.init_with_history(1)
    }

    pub fn init_with_history(&self, limit: u8) -> Result<()> {
        store::init(self, limit)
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
        Transaction::prepare(self, None, batch, None)?.preview()
    }

    pub fn apply(&self, batch: Batch) -> Result<Commit> {
        Transaction::prepare(self, None, batch, None)?.commit()
    }

    pub fn undo(&self, base_revision: u64) -> Result<Commit> {
        Transaction::restore(self, None, Undo::latest(base_revision))?.commit()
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

    pub fn history_since(&self, since: u64) -> Result<HistoryRange> {
        self.data.history_since(since)
    }

    pub fn history_limit(&self) -> u8 {
        self.data.history_limit()
    }

    /// Stable across independent CLI invocations and insensitive to JSON
    /// whitespace. Includes the previous graph, retired IDs and older edits.
    pub fn token(&self) -> Result<String> {
        let mut digest = Sha256::new();
        serde_json::to_writer(&mut digest, &self.data)?;
        Ok(format!("{:x}", digest.finalize()))
    }

    pub fn check_token(&self, token: &str) -> Result<()> {
        if token != self.token()? {
            return Err(Error::Replaced(self.revision()));
        }
        Ok(())
    }

    /// The contents can differ even at the same revision, e.g. a branch switch.
    pub fn same_graph(&self, other: &Snapshot) -> bool {
        self.data == other.data
    }

    // Snapshot-bound edits additionally compare the observed graph under the
    // same lock as the revision check, including the exact undo point.
    pub fn preview(&self, batch: Batch) -> Result<Preview> {
        self.preview_with_history(batch, None)
    }

    pub fn preview_with_history(&self, batch: Batch, limit: Option<u8>) -> Result<Preview> {
        self.check_base(batch.base_revision)?;
        Transaction::prepare(&self.workspace, Some(&self.data), batch, limit)?.preview()
    }

    pub fn apply(&self, batch: Batch) -> Result<Commit> {
        self.apply_with_history(batch, None)
    }

    pub fn apply_with_history(&self, batch: Batch, limit: Option<u8>) -> Result<Commit> {
        self.check_base(batch.base_revision)?;
        Transaction::prepare(&self.workspace, Some(&self.data), batch, limit)?.commit()
    }

    pub fn undo(&self, base_revision: u64) -> Result<Commit> {
        self.undo_revision(Undo::latest(base_revision))
    }

    pub fn preview_undo(&self, undo: Undo) -> Result<Preview> {
        self.check_base(undo.base_revision)?;
        Transaction::restore(&self.workspace, Some(&self.data), undo)?.preview()
    }

    pub fn undo_revision(&self, undo: Undo) -> Result<Commit> {
        self.check_base(undo.base_revision)?;
        Transaction::restore(&self.workspace, Some(&self.data), undo)?.commit()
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
