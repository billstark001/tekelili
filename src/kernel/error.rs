use std::io;
use thiserror::Error;

pub(super) type Result<T> = std::result::Result<T, Error>;

#[derive(Debug, Error)]
pub enum Error {
    #[error("revision conflict: expected {expected}, current {current}")]
    RevisionConflict { expected: u64, current: u64 },
    #[error("revision conflict: graph replaced at revision {0}")]
    Replaced(u64),
    #[error("cannot undo: {id} was also modified at revision {revision}")]
    UndoConflict { id: String, revision: u64 },
    #[error("{at}: {reason}")]
    InputChanged { at: String, reason: String },
    #[error("{0}")]
    Invalid(String),
    #[error("graph not found: {0} (initialize the workspace first)")]
    MissingGraph(std::path::PathBuf),
    #[error("graph data: {0}")]
    Data(#[from] serde_json::Error),
    #[error(transparent)]
    Storage(#[from] io::Error),
}

impl Error {
    pub fn code(&self) -> &'static str {
        match self {
            Self::RevisionConflict { .. } | Self::Replaced(_) => "revision_conflict",
            Self::UndoConflict { .. } => "undo_conflict",
            Self::InputChanged { .. } => "input_changed",
            Self::Invalid(_) => "invalid",
            Self::MissingGraph(_) | Self::Data(_) | Self::Storage(_) => "storage",
        }
    }
}
