use super::{App, Failure, Reply, events::Graphs, security};
use axum::{
    Json,
    body::Bytes,
    extract::State,
    http::{HeaderMap, StatusCode as Code},
};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};
use std::sync::Arc;
use tekelili::{Batch, Snapshot};

type Answer = Reply<Json<Value>>;

fn parse<T: DeserializeOwned>(body: &Bytes) -> Reply<T> {
    // serde also accepts positional arrays for structs. The wire format is
    // deliberately an object, with unknown or duplicate fields rejected.
    if body.trim_ascii_start().first() != Some(&b'{') {
        return Err(Failure::new(Code::BAD_REQUEST, "需要 JSON 对象"));
    }
    serde_json::from_slice(body).map_err(|_| Failure::new(Code::BAD_REQUEST, "无效 JSON 或参数"))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Empty {}

pub(super) async fn state(State(app): State<App>, body: Bytes) -> Answer {
    parse::<Empty>(&body)?;
    let graphs = app.graphs;
    tokio::task::spawn_blocking(move || {
        let (snapshot, generation) = graphs.current(None)?;
        Ok(Json(json!({
            "workspace": graphs.workspace.root().file_name().unwrap_or_default().to_string_lossy(),
            "revision": snapshot.revision(),
            "generation": generation,
            "version": env!("CARGO_PKG_VERSION"),
            "commit": option_env!("TKLL_BUILD_COMMIT").unwrap_or("dev"),
            "items": snapshot.items(),
            "checks": snapshot.checks(),
            "history": snapshot.history(),
        })))
    })
    .await
    .map_err(Failure::internal)?
}

async fn execute(
    graphs: Arc<Graphs>,
    headers: HeaderMap,
    action: impl FnOnce(&Graphs, &Snapshot) -> Reply<Value> + Send + 'static,
) -> Answer {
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
struct Undo {
    base_revision: u64,
}

pub(super) async fn undo(State(app): State<App>, headers: HeaderMap, body: Bytes) -> Answer {
    let undo: Undo = parse(&body)?;
    execute(app.graphs, headers, move |graphs, snapshot| {
        let receipt = snapshot.undo(undo.base_revision)?;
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
            return Err(Failure::new(Code::CONFLICT, "图已更新，请刷新"));
        }
        let source = snapshot
            .source(&reference.id, reference.index)
            .ok_or_else(|| Failure::new(Code::NOT_FOUND, "找不到登记的引用"))?;
        let bytes = security::read(&graphs.workspace, &source.path)?;
        let text = std::str::from_utf8(&bytes)
            .map_err(|_| Failure::new(Code::UNSUPPORTED_MEDIA_TYPE, "仅支持 UTF-8 文本"))?;
        let captured = source
            .capture_bytes(&bytes)
            .map_err(|_| Failure::new(Code::CONFLICT, "引用超出范围"))?;
        if captured.sha256 != source.sha256 {
            return Err(Failure::new(Code::CONFLICT, "引用内容已变化，请核对"));
        }

        let restricted = captured.file_sha256 != source.file_sha256
            || (source.context_sha256.is_some()
                && captured.context_sha256 != source.context_sha256);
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
            return Err(Failure::new(Code::PAYLOAD_TOO_LARGE, "引用片段超过 64 KiB"));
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
