use super::{App, Failure, Reply, events::Graphs, security};
use crate::preferences;
use axum::{
    Json,
    body::Bytes,
    extract::State,
    http::{HeaderMap, StatusCode as Code},
    response::{IntoResponse, Response},
};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{Value, json};
use std::{borrow::Cow, collections::BTreeMap, sync::Arc};
use tekelili::{Batch, History, Item, Snapshot, Undo};

type Answer = Reply<Json<Value>>;

fn parse<T: DeserializeOwned>(body: &Bytes) -> Reply<T> {
    // serde also accepts positional arrays for structs. The wire format is
    // deliberately an object, with unknown or duplicate fields rejected.
    if body.trim_ascii_start().first() != Some(&b'{') {
        return Err(Failure::invalid("Expected a JSON object"));
    }
    serde_json::from_slice(body).map_err(Failure::invalid)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Empty {}

#[derive(Deserialize)]
#[serde(untagged)]
enum PreferencesRequest {
    Read(Empty),
    Write(preferences::Change),
}

pub(super) async fn preferences(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let change = match parse(&body)? {
        PreferencesRequest::Read(_) => None,
        PreferencesRequest::Write(change) => {
            security::instance(&headers, &app.graphs.instance)?;
            Some(change)
        }
    };
    // Neither hold the graph lock nor require the graph to be available.
    let result = tokio::task::spawn_blocking(move || preferences::access(change))
        .await
        .map_err(Failure::internal)?;
    result.map(|prefs| Json(json!(prefs))).map_err(|error| {
        let (status, code) = match error {
            preferences::Error::Conflict => (Code::CONFLICT, "preferences_conflict"),
            preferences::Error::Invalid(_) => (Code::UNPROCESSABLE_ENTITY, "preferences_invalid"),
            preferences::Error::Unavailable(_) => {
                (Code::INTERNAL_SERVER_ERROR, "preferences_unavailable")
            }
        };
        Failure::new(status, code, error)
    })
}

// A CLI repair can stand on its own. Here the source is already in the same
// snapshot under items[id].sources[sourceIndex]. Keep the full candidate.
fn map_check(check: tekelili::Check<'_>) -> Value {
    let mut row = json!(check);
    row.as_object_mut()
        .expect("check is an object")
        .remove("source");
    row["status"] = json!(if !check.evidence.matches {
        "mismatch"
    } else if check.evidence.warning_code.is_some() {
        "excerpt"
    } else {
        "matched"
    });
    row
}

#[derive(Serialize)]
struct StateBody<'a> {
    workspace: Cow<'a, str>,
    revision: u64,
    instance: &'a str,
    generation: u64,
    version: &'static str,
    commit: &'static str,
    items: &'a BTreeMap<String, Item>,
    checks: Vec<Value>,
    history: History,
    #[serde(rename = "historyLimit")]
    history_limit: u8,
}

pub(super) async fn state(State(app): State<App>, body: Bytes) -> Reply<Response> {
    parse::<Empty>(&body)?;
    let graphs = app.graphs;
    tokio::task::spawn_blocking(move || {
        let (snapshot, generation) = graphs.current(None)?;
        // Serialize directly from the snapshot on this blocking worker, without
        // building a second JSON object tree on the async request path.
        let state = StateBody {
            workspace: graphs
                .workspace
                .root()
                .file_name()
                .unwrap_or_default()
                .to_string_lossy(),
            revision: snapshot.revision(),
            instance: &graphs.instance,
            generation,
            version: env!("CARGO_PKG_VERSION"),
            commit: option_env!("TKLL_BUILD_COMMIT").unwrap_or("dev"),
            items: snapshot.items(),
            checks: snapshot.checks().into_iter().map(map_check).collect(),
            history: snapshot.history(),
            history_limit: snapshot.history_limit(),
        };
        Ok(Json(state).into_response())
    })
    .await
    .map_err(Failure::internal)?
}

async fn execute(
    graphs: Arc<Graphs>,
    headers: HeaderMap,
    action: impl FnOnce(&Graphs, &Snapshot) -> Reply<Value> + Send + 'static,
) -> Answer {
    security::instance(&headers, &graphs.instance)?;
    let generation = security::generation(&headers)?;
    tokio::task::spawn_blocking(move || {
        let (snapshot, _) = graphs.current(Some(generation))?;
        action(&graphs, &snapshot).map(Json)
    })
    .await
    .map_err(Failure::internal)?
}

pub(super) async fn preview(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let batch: Batch = parse(&body)?;
    execute(app.graphs, headers, move |_, snapshot| {
        Ok(json!(snapshot.preview(batch)?))
    })
    .await
}

pub(super) async fn apply(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let batch: Batch = parse(&body)?;
    execute(app.graphs, headers, move |graphs, snapshot| {
        let receipt = snapshot.apply(batch)?;
        // Even if a second writer has already advanced the graph, acknowledge
        // only this request's revision. Never turn a committed write into a retry.
        let _ = graphs.current(None);
        Ok(json!(receipt))
    })
    .await
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct HistoryRequest {
    revision: u64,
    since: u64,
}

pub(super) async fn history(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let request: HistoryRequest = parse(&body)?;
    execute(app.graphs, headers, move |_, snapshot| {
        if snapshot.revision() != request.revision {
            return Err(tekelili::Error::RevisionConflict {
                expected: request.revision,
                current: snapshot.revision(),
            }
            .into());
        }
        Ok(json!(snapshot.history_since(request.since)?))
    })
    .await
}

pub(super) async fn preview_undo(
    State(app): State<App>,
    headers: HeaderMap,
    body: Bytes,
) -> Answer {
    let undo: Undo = parse(&body)?;
    execute(app.graphs, headers, move |_, snapshot| {
        Ok(json!(snapshot.preview_undo(undo)?))
    })
    .await
}

pub(super) async fn undo(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let undo: Undo = parse(&body)?;
    execute(app.graphs, headers, move |graphs, snapshot| {
        let receipt = snapshot.undo_revision(undo)?;
        let _ = graphs.current(None);
        Ok(json!(receipt))
    })
    .await
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Reference {
    id: String,
    index: usize,
    revision: u64,
}

pub(super) async fn source(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let reference: Reference = parse(&body)?;
    execute(app.graphs, headers, move |graphs, snapshot| {
        if reference.revision != snapshot.revision() {
            return Err(Failure::new(
                Code::CONFLICT,
                "revision_conflict",
                "Graph revision changed",
            )
            .with_params(json!({"expected": reference.revision, "current": snapshot.revision()})));
        }
        let source = snapshot
            .source(&reference.id, reference.index)
            .ok_or_else(|| {
                Failure::new(
                    Code::NOT_FOUND,
                    "source_not_found",
                    "Unknown source reference",
                )
            })?;
        let bytes = security::read(&graphs.workspace, &source.path)?;
        let text = std::str::from_utf8(&bytes).map_err(|_| {
            Failure::new(
                Code::UNSUPPORTED_MEDIA_TYPE,
                "invalid_utf8",
                "Expected UTF-8 text",
            )
        })?;
        let captured = source.capture_bytes(&bytes).map_err(|_| {
            Failure::new(
                Code::CONFLICT,
                "source_out_of_range",
                "Source range no longer exists",
            )
            .with_params(json!({"at": source.location()}))
        })?;
        if !captured.sha256.eq_ignore_ascii_case(&source.sha256) {
            return Err(
                Failure::new(Code::CONFLICT, "source_changed", "Source content changed")
                    .with_params(json!({"at": source.location()})),
            );
        }

        let restricted =
            !source.file_version_matches(&captured) || !source.context_matches(&captured);
        let start = source.start.unwrap_or(1);
        let end = source
            .end
            .or(source.start)
            .unwrap_or_else(|| text.lines().count());
        let first = if restricted {
            start
        } else {
            start.saturating_sub(3).max(1)
        };
        let last = if restricted { end } else { end + 3 };
        let mut lines: Vec<_> = text
            .lines()
            .skip(first - 1)
            .take((last + 1 - first).min(120))
            .collect();
        let selected;
        if restricted && let Some([l, r]) = source.columns {
            selected = lines[0]
                .chars()
                .skip(l - 1)
                .take(r - l + 1)
                .collect::<String>();
            lines[0] = &selected;
        }
        if lines.join("\n").len() > 64 * 1024 {
            return Err(Failure::new(
                Code::PAYLOAD_TOO_LARGE,
                "source_too_large",
                "Source excerpt exceeds 64 KiB",
            ));
        }
        let mut excerpt = json!({
            "at": source.location(), "first": first, "start": start, "end": end,
            "lines": lines, "truncated": first + lines.len() <= end,
        });
        if restricted {
            excerpt["excerptOnly"] = json!(true);
        } else if let Some(columns) = source.columns {
            excerpt["columns"] = json!(columns);
        }
        Ok(excerpt)
    })
    .await
}
