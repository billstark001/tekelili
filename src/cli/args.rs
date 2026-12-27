use clap::{Parser, Subcommand};
use std::path::PathBuf;
use tekelili::Predicate;

#[derive(Parser)]
#[command(
    name = "tkll",
    version,
    about = "Read and edit local software concepts"
)]
pub(super) struct Cli {
    /// Source workspace. Relative source paths always start here.
    #[arg(long, global = true, default_value = ".")]
    pub(super) root: PathBuf,
    /// Override graph file (relative to the shell's current directory).
    #[arg(long, global = true)]
    pub(super) graph: Option<PathBuf>,
    #[arg(long, global = true)]
    pub(super) json: bool,
    /// Keep full SHA-256 digests in JSON find, expand, preview, and history output.
    #[arg(long, global = true)]
    pub(super) full_digests: bool,
    #[command(subcommand)]
    pub(super) command: Command,
}

#[derive(Subcommand)]
pub(super) enum Command {
    /// Create an empty graph.
    Init {
        /// Retain 1..64 edits. More than one opts into the extended graph format.
        #[arg(long, default_value_t = 1)]
        history_limit: u8,
    },
    /// Open this workspace in a local browser and watch the graph for changes.
    Serve {
        /// Listen on this loopback port. Zero selects an available port.
        #[arg(long, default_value_t = 0)]
        port: u16,
        /// Print the URL without launching a browser.
        #[arg(long)]
        no_open: bool,
    },
    /// Search IDs, names, predicates and notes, or list all items.
    Find {
        term: Option<String>,
        #[arg(long, value_name = "PATH[:LINE[-END][:COLUMN[-END]]]")]
        source: Option<String>,
        /// Return only annotations and check their registered evidence.
        #[arg(long)]
        notes: bool,
        /// Limit annotations to an exact abstraction or relation ID (implies --notes).
        #[arg(long)]
        target: Option<String>,
    },
    /// Show one ID, its neighbors and annotations.
    Show { id: String },
    /// Follow edges in both directions unless restricted.
    Expand {
        id: String,
        #[arg(long, default_value_t = 1)]
        depth: usize,
        #[arg(long, conflicts_with = "outgoing")]
        incoming: bool,
        #[arg(long)]
        outgoing: bool,
        /// Exact predicate, e.g. tkll:contains or text:tkll:contains for literal text.
        #[arg(long = "relation")]
        relations: Vec<Predicate>,
    },
    /// Compare stored source ranges with working files.
    Status {
        id: Option<String>,
        /// Suggest unique same-file matches without writing the graph.
        #[arg(long)]
        candidates: bool,
    },
    /// Print a source reference with its current content digest.
    Anchor {
        path: String,
        start: Option<usize>,
        end: Option<usize>,
        #[arg(long, num_args = 2)]
        columns: Option<Vec<usize>>,
    },
    /// Read a JSON batch from stdin. Updates replace complete items.
    Apply {
        #[arg(long)]
        preview: bool,
        /// Require the exact graph observed in a prior show or preview.
        #[arg(long)]
        base_token: Option<String>,
        /// Change retention with this edit (1..64). Reducing it discards older history.
        #[arg(long)]
        history_limit: Option<u8>,
    },
    /// Reverse the last or a specific retained edit as a new revision.
    Undo {
        #[arg(long)]
        base_revision: u64,
        #[arg(long)]
        base_token: Option<String>,
        /// Reverse this edit only. Reject if a later edit changed the same IDs.
        #[arg(long)]
        revision: Option<u64>,
        #[arg(long)]
        author: Option<String>,
        #[arg(long)]
        preview: bool,
    },
    /// Display the last edit or all retained edits after a revision.
    History {
        /// Exclusive lower bound. Check complete before relying on the range.
        #[arg(long)]
        since: Option<u64>,
    },
}
