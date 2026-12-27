use anyhow::Result;
use serde::Serialize;
use serde_json::Value;
use std::collections::BTreeMap;
use tekelili::{Body::*, Check, History, Item, Preview, Selection, Snapshot};

pub(super) fn json(value: &impl Serialize) -> Result<()> {
    println!("{}", serde_json::to_string_pretty(value)?);
    Ok(())
}

// Compact just the source records. Item IDs and annotation text may themselves
// be named "sha256" or "sources". Keep the kernel's edit representation intact.
fn positions_only(item: &mut Value) {
    if let Some(sources) = item.get_mut("sources").and_then(Value::as_array_mut) {
        for source in sources.iter_mut().filter_map(Value::as_object_mut) {
            for field in ["sha256", "file_sha256", "context_sha256"] {
                source.remove(field);
            }
        }
    }
}

pub(super) fn history(history: &History, full_digests: bool) -> Result<Value> {
    let mut value = serde_json::to_value(history)?;
    if !full_digests && let Some(changes) = value["changes"].as_array_mut() {
        for change in changes {
            positions_only(&mut change["before"]);
            positions_only(&mut change["after"]);
        }
    }
    Ok(value)
}

pub(super) fn preview(snapshot: &Snapshot, result: Preview, full: bool) -> Result<()> {
    json(&serde_json::json!({
        "revision": result.revision,
        "baseToken": snapshot.token()?,
        "historyLimit": result.history_limit,
        "preview": history(&result.preview, full)?,
    }))
}

fn summary(items: &BTreeMap<String, Item>, id: &str, item: &Item) -> String {
    let title = |id: &str| {
        if let Abstraction { name, .. } = &items[id].body {
            format!("{id} {name}")
        } else {
            id.to_owned()
        }
    };
    let body = match &item.body {
        Abstraction { name, description } => format!("{name} {description}"),
        Annotation {
            target,
            content,
            origin,
            ..
        } => format!("@{target} {content} ({origin})"),
        Relation {
            from,
            predicate,
            to,
            description,
        } => format!("{} -{predicate}-> {} {description}", title(from), title(to)),
        Placement {
            target,
            level,
            center,
            size,
            primary,
        } => format!("@{target} L{level} {center:?} {size:?} primary={primary}"),
    };
    let refs = item
        .sources
        .iter()
        .map(|s| format!(" {}", s.location()))
        .collect::<String>();
    format!("[{id}] {}{refs}", body.trim_end())
}

pub(super) fn selection(
    snapshot: &Snapshot,
    result: Selection,
    structured: bool,
    full_digests: bool,
) -> Result<()> {
    if structured {
        if full_digests {
            return json(&result);
        }
        let mut value = serde_json::to_value(&result)?;
        if let Some(items) = value["items"].as_object_mut() {
            items.values_mut().for_each(positions_only);
        }
        return json(&value);
    }
    println!(
        "revision {} | {} items{}",
        result.revision,
        result.items.len(),
        if result.truncated == Some(true) {
            " | depth limited"
        } else {
            ""
        }
    );
    for (id, item) in result.items {
        println!("{}", summary(snapshot.items(), id, item));
        if let Some(checks) = &result.note_checks {
            for check in &checks[id] {
                if let Some(problem) = &check.problem {
                    println!("  ? {problem} (check the original before relying on this note)");
                } else if let Some(warning) = check.warning {
                    println!("  ? {}: {warning}", check.at);
                }
            }
        }
    }
    Ok(())
}

pub(super) fn status(
    revision: u64,
    checks: Vec<Check>,
    candidates: bool,
    structured: bool,
) -> Result<()> {
    let review = candidates
        .then_some("Read only. Interpretation and coverage of new consumers are unverified.");
    if structured {
        #[derive(Serialize)]
        struct Status<'a> {
            revision: u64,
            checks: Vec<Check<'a>>,
            scope: &'static str,
            #[serde(skip_serializing_if = "Option::is_none")]
            review: Option<&'static str>,
        }
        return json(&Status {
            revision,
            checks,
            scope: "recorded source ranges only",
            review,
        });
    }

    let failed = checks.iter().filter(|c| !c.evidence.matches).count();
    println!(
        "revision {revision} | {failed}/{} recorded ranges do not match",
        checks.len()
    );
    for Check { id, evidence, .. } in checks {
        if let Some(problem) = evidence.problem {
            println!("[{id}] ? {problem}");
            if let Some(relocation) = evidence.relocation
                && let Some(reason) = relocation.reason
            {
                if let Some(at) = relocation.candidate_at {
                    println!("  -> {at} ({reason}, review before applying)");
                } else {
                    println!("  {reason}");
                }
            }
        } else {
            println!("[{id}] = {}", evidence.at);
        }
        if let Some(warning) = evidence.warning {
            println!("  {warning}");
        }
    }
    if let Some(scope) = review {
        println!("{scope}");
    }
    Ok(())
}
