mod args;
mod output;

use anyhow::{Context, Result};
use args::{Cli, Command::*};
use clap::Parser;
use tekelili::{Batch, Direction, Undo as UndoRequest, Workspace};

pub(super) fn run() -> Result<()> {
    let cli = Cli::parse();
    let workspace = Workspace::open(&cli.root, cli.graph).context("workspace")?;
    match cli.command {
        Init { history_limit } => {
            workspace.init_with_history(history_limit)?;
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
        Apply {
            preview,
            base_token,
            history_limit,
        } => {
            // Parse before entering the kernel, so a slow pipe cannot block other writers.
            let batch: Batch =
                serde_json::from_reader(std::io::stdin().lock()).context("invalid batch")?;
            if !preview && base_token.is_none() && history_limit.is_none() {
                return output::json(&workspace.apply(batch)?);
            }
            let snapshot = workspace.snapshot()?;
            if let Some(token) = base_token {
                snapshot.check_token(&token)?;
            }
            if preview {
                let result = snapshot.preview_with_history(batch, history_limit)?;
                output::preview(&snapshot, result, cli.full_digests)
            } else {
                output::json(&snapshot.apply_with_history(batch, history_limit)?)
            }
        }
        Undo {
            base_revision,
            base_token,
            revision,
            author,
            preview,
        } => {
            let snapshot = workspace.snapshot()?;
            if let Some(token) = base_token {
                snapshot.check_token(&token)?;
            }
            let undo = UndoRequest {
                base_revision,
                revision,
                author,
            };
            if preview {
                output::preview(&snapshot, snapshot.preview_undo(undo)?, cli.full_digests)
            } else {
                output::json(&snapshot.undo_revision(undo)?)
            }
        }
        History { since } => {
            let snapshot = workspace.snapshot()?;
            if let Some(since) = since {
                let range = snapshot.history_since(since)?;
                let entries = range
                    .entries
                    .iter()
                    .map(|h| output::history(h, cli.full_digests))
                    .collect::<Result<Vec<_>>>()?;
                output::json(&serde_json::json!({
                    "revision": range.revision, "since": range.since,
                    "historyLimit": range.history_limit, "complete": range.complete,
                    "baseToken": snapshot.token()?, "entries": entries,
                }))
            } else {
                output::json(&output::history(&snapshot.history(), cli.full_digests)?)
            }
        }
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
            if cli.json {
                let mut result = serde_json::to_value(snapshot.show(&id)?)?;
                result["baseToken"] = snapshot.token()?.into();
                return output::json(&result);
            }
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
