//! Local browser transport. Only this binary knows about HTTP and the browser.
mod api;
mod assets;
mod events;
mod security;

use anyhow::{Context, Result};
use axum::{
    Json, Router,
    http::StatusCode,
    middleware,
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde_json::json;
use std::{io::Write, sync::Arc};
use tekelili::Workspace;

#[derive(Clone)]
struct App {
    graphs: Arc<events::Graphs>,
    assets: Arc<assets::Assets>,
}

#[derive(Debug)]
struct Failure(StatusCode, &'static str, String);
type Reply<T> = Result<T, Failure>;

impl Failure {
    fn new(status: StatusCode, message: &str) -> Self {
        Self(
            status,
            status.canonical_reason().unwrap_or("error"),
            message.to_owned(),
        )
    }

    fn internal(error: impl std::fmt::Display) -> Self {
        eprintln!("tkll serve: {error}");
        Self::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            "服务出错，请核对当前修订",
        )
    }
}

impl IntoResponse for Failure {
    fn into_response(self) -> Response {
        (self.0, Json(json!({"code": self.1, "error": self.2}))).into_response()
    }
}

impl From<tekelili::Error> for Failure {
    fn from(error: tekelili::Error) -> Self {
        let status = match error.code() {
            "revision_conflict" | "input_changed" => StatusCode::CONFLICT,
            "storage" => StatusCode::INTERNAL_SERVER_ERROR,
            _ => StatusCode::UNPROCESSABLE_ENTITY,
        };
        Self(status, error.code(), error.to_string())
    }
}

pub fn serve(workspace: Workspace, port: u16, no_open: bool) -> Result<()> {
    let assets = Arc::new(assets::load()?);
    tokio::runtime::Runtime::new()?.block_on(async {
        let listener = tokio::net::TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, port))
            .await
            .context("bind local map server")?;
        let host = listener.local_addr()?.to_string();
        let graphs = events::Graphs::start(workspace)?;
        let router = Router::new()
            .route("/api/events", get(events::subscribe))
            .route("/api/state", post(api::state))
            .route("/api/source", post(api::source))
            .route("/api/preview", post(api::preview))
            .route("/api/apply", post(api::apply))
            .route("/api/undo", post(api::undo))
            .fallback(get(assets::get))
            .layer(middleware::from_fn_with_state(
                host.clone(),
                security::guard,
            ))
            .with_state(App { graphs, assets });

        let url = format!("http://{host}/");
        println!("{url}");
        std::io::stdout().flush()?;
        if !no_open {
            tokio::task::spawn_blocking(move || {
                if let Err(error) = webbrowser::open(&url) {
                    eprintln!("浏览器打开失败，请手动访问 {url} ({error})");
                }
            });
        }
        // An idle SSE stream must not hold the process open after Ctrl+C.
        tokio::select! {
            result = axum::serve(listener, router) => result?,
            result = tokio::signal::ctrl_c() => result?,
        }
        Ok(())
    })
}
