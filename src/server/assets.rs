use super::{App, Failure, Reply};
use anyhow::Result;
use axum::{
    body::Bytes,
    extract::State,
    http::{StatusCode, Uri, header},
    response::IntoResponse,
};
use std::collections::HashMap;

pub(super) type Assets = HashMap<&'static str, (&'static str, Bytes)>;

#[cfg(feature = "embed-ui")]
macro_rules! asset {
    ($name:literal) => {
        Bytes::from_static(include_bytes!(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/target/map/",
            $name
        )))
    };
}

#[cfg(not(feature = "embed-ui"))]
macro_rules! asset {
    ($name:literal) => {{
        use anyhow::Context;
        let path = concat!(env!("CARGO_MANIFEST_DIR"), "/target/map/", $name);
        Bytes::from(std::fs::read(path).with_context(|| format!(
            "missing UI asset {path}. Run pnpm --dir map install --frozen-lockfile && pnpm --dir map build"
        ))?)
    }};
}

// Only ship these files. In particular, a user's project cannot supply scripts.
pub(super) fn load() -> Result<Assets> {
    const JS: &str = "text/javascript; charset=utf-8";
    Ok(HashMap::from([
        ("/", ("text/html; charset=utf-8", asset!("index.html"))),
        ("/map.css", ("text/css; charset=utf-8", asset!("map.css"))),
        ("/icon.svg", ("image/svg+xml", asset!("icon.svg"))),
        ("/map.js", (JS, asset!("map.js"))),
        ("/icons.js", (JS, asset!("icons.js"))),
        ("/layout.js", (JS, asset!("layout.js"))),
        ("/routing.js", (JS, asset!("routing.js"))),
        ("/dialogs.js", (JS, asset!("dialogs.js"))),
        ("/labels.js", (JS, asset!("labels.js"))),
        ("/sync.js", (JS, asset!("sync.js"))),
    ]))
}

pub(super) async fn get(State(app): State<App>, uri: Uri) -> Reply<impl IntoResponse> {
    let (mime, bytes) = app
        .assets
        .get(uri.path())
        .ok_or_else(|| Failure::new(StatusCode::NOT_FOUND, "找不到资源"))?;
    Ok(([(header::CONTENT_TYPE, *mime)], bytes.clone()))
}
