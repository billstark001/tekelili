use anyhow::Result;
use serde::Serialize;
use std::collections::BTreeMap;
use tekelili::{Body::*, Check, Item, Selection, Snapshot};

pub(super) fn json(value: &impl Serialize) -> Result<()> {
    println!("{}", serde_json::to_string_pretty(value)?);
    Ok(())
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

pub(super) fn selection(snapshot: &Snapshot, result: Selection, structured: bool) -> Result<()> {
    if structured {
        return json(&result);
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
