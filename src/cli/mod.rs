mod args;
mod output;

use anyhow::{Context, Result};
use args::{Cli, Command::*};
use clap::Parser;
use tekelili::{Batch, Direction, Workspace};

pub(super) fn run() -> Result<()> {
    let cli = Cli::parse();
    let workspace = Workspace::open(&cli.root, cli.graph).context("workspace")?;
    match cli.command {
        Init => {
            workspace.init()?;
            output::json(&serde_json::json!({"revision":0,"graph":workspace.graph_path()}))
        }
        Serve { port, no_open } => crate::server::serve(workspace, port, no_open),
        Anchor {
            path,
            start,
            end,
            columns,
        } => {
            let captured = workspace.anchor(path, start, end, columns.map(|c| [c[0], c[1]]))?;
            if captured.start.is_some() && captured.context_sha256.is_none() {
                eprintln!(
                    "warning: {}: no usable context for relocation. The original range can still be checked. Choose a range with meaningful neighboring lines or rebind manually if it moves.",
                    captured.location()
                );
            }
            output::json(&captured)
        }
        Apply { preview } => {
            // Parse before entering the kernel, so a slow pipe cannot block other writers.
            let batch: Batch =
                serde_json::from_reader(std::io::stdin().lock()).context("invalid batch")?;
            if preview {
                let result = workspace.preview(batch)?;
                output::json(&serde_json::json!({
                    "revision": result.revision,
                    "preview": output::history(&result.preview, cli.full_digests)?,
                }))
            } else {
                output::json(&workspace.apply(batch)?)
            }
        }
        Undo { base_revision } => output::json(&workspace.undo(base_revision)?),
        History => output::json(&output::history(
            &workspace.snapshot()?.history(),
            cli.full_digests,
        )?),
        Status { id, candidates } => {
            let snapshot = workspace.snapshot()?;
            let checks = snapshot.status(id.as_deref(), candidates)?;
            output::status(snapshot.revision(), checks, candidates, cli.json)
        }
        Find {
            term,
            source,
            notes,
            target,
        } => {
            let snapshot = workspace.snapshot()?;
            let found = snapshot.find(
                term.as_deref().unwrap_or(""),
                source.as_deref(),
                notes,
                target.as_deref(),
            );
            output::selection(&snapshot, found, cli.json, cli.full_digests)
        }
        Show { id } => {
            let snapshot = workspace.snapshot()?;
            output::selection(&snapshot, snapshot.show(&id)?, cli.json, true)
        }
        Expand {
            id,
            depth,
            incoming,
            outgoing,
            relations,
        } => {
            let snapshot = workspace.snapshot()?;
            let direction = if incoming {
                Direction::Incoming
            } else if outgoing {
                Direction::Outgoing
            } else {
                Direction::Both
            };
            let found = snapshot.expand(&id, depth, direction, &relations)?;
            output::selection(&snapshot, found, cli.json, cli.full_digests)
        }
    }
}
