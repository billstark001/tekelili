mod error;
pub use error::Error;

macro_rules! ensure {
    ($valid:expr, $($message:tt)+) => {
        if !$valid {
            return Err($crate::Error::Invalid(format!($($message)+)));
        }
    };
}

mod model;
mod predicate;
mod query;
mod source;
mod store;
#[cfg(windows)]
mod windows;
mod workspace;

pub use model::{Body, Item};
pub use predicate::{BuiltinPredicate, Predicate};
pub use query::{Check, Direction, Selection};
pub use source::{Evidence, Relocation, Source};
pub use store::{Batch, Change, Commit, History, HistoryRange, Operation, Preview, Undo};
pub use workspace::{Snapshot, Workspace};
