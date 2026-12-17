mod model;
mod query;
mod source;
mod store;
use anyhow::{Context, Result, ensure};
use clap::{Parser, Subcommand};
use model::Graph;
use serde_json::{Value, json};
use source::Source;
use std::{fs, path::PathBuf};

#[derive(Parser)]
#[command(version, about = "Read and edit local software concepts")]
struct Cli {
    /// Source workspace. Relative source paths always start here.
    #[arg(long, global = true, default_value = ".")]
    root: PathBuf,
    /// Override graph file (relative to the shell's current directory).
    #[arg(long, global = true)]
    graph: Option<PathBuf>,
    #[arg(long, global = true)]
    json: bool,
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Create an empty graph.
    Init,
    /// Search IDs, names, predicates and notes, or list all items.
    Find {
        term: Option<String>,
        #[arg(long, value_name = "PATH[:LINE[-END][:COLUMN[-END]]]")]
        source: Option<String>,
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
        #[arg(long = "relation")]
        relations: Vec<String>,
    },
    /// Compare stored source ranges with working files.
    Status { id: Option<String> },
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
    },
    /// Restore the preceding graph as a new revision.
    Undo {
        #[arg(long)]
        base_revision: u64,
    },
    /// Display the last edit and list changed IDs.
    History,
}

fn print_result(graph: &Graph, result: Value, structured: bool) {
    if !structured && let Some(checks) = result["checks"].as_array() {
        let failed = checks.iter().filter(|c| c["matches"] == false).count();
        println!(
            "revision {} | {failed}/{} recorded ranges need review",
            graph.revision,
            checks.len()
        );
        for check in checks {
            let id = check["id"].as_str().unwrap();
            if let Some(problem) = check["problem"].as_str() {
                println!("[{id}] ? {problem}");
            } else {
                println!("[{id}] = {}", check["at"].as_str().unwrap());
            }
        }
    } else if !structured && let Some(items) = result["items"].as_object() {
        println!(
            "revision {} | {} items{}",
            graph.revision,
            items.len(),
            if result["truncated"] == true {
                " | depth limited"
            } else {
                ""
            }
        );
        for id in items.keys() {
            println!("{}", graph.summary(id, &graph.items[id]));
        }
    } else {
        println!("{}", serde_json::to_string_pretty(&result).unwrap());
    }
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    let root = fs::canonicalize(cli.root).context("workspace")?;
    ensure!(root.is_dir(), "expected workspace directory");
    let file = cli
        .graph
        .unwrap_or_else(|| root.join(".tekelili/graph.json"));
    ensure!(
        file.file_name().is_some() && !file.is_dir(),
        "expected graph file path"
    );
    let file = file.canonicalize().unwrap_or(file);
    use Command::*;
    let result = match cli.command {
        Init | Apply { .. } | Undo { .. } => store::write(&root, &file, cli.command)?,
        Anchor {
            path,
            start,
            end,
            columns,
        } => {
            let mut source = Source {
                path,
                start,
                end,
                columns: columns.map(|c| [c[0], c[1]]),
                ..Default::default()
            };
            source.sha256 = source.digest(&root, &file)?;
            json!(source)
        }
        cmd => {
            let data = store::read(&file)?;
            let g = &data.current;
            let output = match cmd {
                Find { term, source } => g.find(term.as_deref().unwrap_or(""), source.as_deref()),
                Show { id } => g.show(&id)?,
                Expand {
                    id,
                    depth,
                    incoming,
                    outgoing,
                    relations,
                } => g.expand(&id, depth, incoming, outgoing, &relations)?,
                Status { id } => {
                    if let Some(id) = &id {
                        ensure!(g.items.contains_key(id), "unknown id {id}");
                    }
                    let mut checks = Vec::new();
                    for (key, item) in &g.items {
                        if id.as_ref().is_some_and(|i| i != key) {
                            continue;
                        }
                        for source in &item.sources {
                            let problem =
                                source.check(&root, &file).err().map(|e| format!("{e:#}"));
                            checks.push(json!({"id":key,"at":source.location(),"matches":problem.is_none(),"problem":problem}));
                        }
                    }
                    json!({"revision":g.revision,"scope":"recorded source ranges only","checks":checks})
                }
                History => data.history(),
                _ => unreachable!(),
            };
            print_result(g, output, cli.json);
            return Ok(());
        }
    };
    println!("{}", serde_json::to_string_pretty(&result)?);
    Ok(())
}
