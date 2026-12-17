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
        #[arg(long = "relation")]
        relations: Vec<String>,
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
            "revision {} | {failed}/{} recorded ranges do not match",
            graph.revision,
            checks.len()
        );
        for check in checks {
            let id = check["id"].as_str().unwrap();
            if let Some(problem) = check["problem"].as_str() {
                println!("[{id}] ? {problem}");
                if let Some(reason) = check["reason"].as_str() {
                    if let Some(at) = check["candidateAt"].as_str() {
                        println!("  -> {at} ({reason}, review before applying)");
                    } else {
                        println!("  {reason}");
                    }
                }
            } else {
                println!("[{id}] = {}", check["at"].as_str().unwrap());
            }
            if let Some(warning) = check["warning"].as_str() {
                println!("  {warning}");
            }
        }
        if let Some(scope) = result["review"].as_str() {
            println!("{scope}");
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
            if let Some(checks) = result["noteChecks"][id].as_array() {
                for check in checks {
                    if let Some(problem) = check["problem"].as_str() {
                        println!("  ? {problem} (check the original before relying on this note)");
                    } else if let Some(warning) = check["warning"].as_str() {
                        println!("  ? {}: {warning}", check["at"].as_str().unwrap());
                    }
                }
            }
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
            let source = Source {
                path,
                start,
                end,
                columns: columns.map(|c| [c[0], c[1]]),
                ..Default::default()
            };
            let captured = source.capture(&root, &file)?;
            if captured.start.is_some() && captured.context_sha256.is_none() {
                eprintln!(
                    "warning: {}: no usable context for relocation. The original range can still be checked. Choose a range with meaningful neighboring lines or rebind manually if it moves.",
                    captured.location()
                );
            }
            json!(captured)
        }
        cmd => {
            let data = store::read(&file)?;
            let g = &data.current;
            let output = match cmd {
                Find {
                    term,
                    source,
                    notes,
                    target,
                } => {
                    let notes = notes || target.is_some();
                    let mut found = g.find(
                        term.as_deref().unwrap_or(""),
                        source.as_deref(),
                        notes,
                        target.as_deref(),
                    );
                    if notes {
                        let mut checks = serde_json::Map::new();
                        for id in found["items"].as_object().unwrap().keys() {
                            let evidence = g.items[id]
                                .sources
                                .iter()
                                .map(|s| s.inspect(&root, &file, false));
                            checks.insert(id.clone(), Value::Array(evidence.collect()));
                        }
                        found["noteChecks"] = Value::Object(checks);
                    }
                    found
                }
                Show { id } => g.show(&id)?,
                Expand {
                    id,
                    depth,
                    incoming,
                    outgoing,
                    relations,
                } => g.expand(&id, depth, incoming, outgoing, &relations)?,
                Status { id, candidates } => {
                    if let Some(id) = &id {
                        ensure!(g.items.contains_key(id), "unknown id {id}");
                    }
                    let mut checks = Vec::new();
                    for (key, item) in &g.items {
                        if id.as_ref().is_some_and(|i| i != key) {
                            continue;
                        }
                        for (index, source) in item.sources.iter().enumerate() {
                            let mut check = source.inspect(&root, &file, candidates);
                            check["id"] = json!(key);
                            if candidates {
                                check["sourceIndex"] = json!(index);
                            }
                            checks.push(check);
                        }
                    }
                    let mut result = json!({
                        "revision": g.revision,
                        "scope": "recorded source ranges only",
                        "checks": checks
                    });
                    if candidates {
                        result["review"] = json!(
                            "Read only. Interpretation and coverage of new consumers are unverified."
                        );
                    }
                    result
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
