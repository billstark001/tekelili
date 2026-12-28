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
use serde_json::{Value, json};
use std::{io::Write, sync::Arc};
use tekelili::Workspace;

#[derive(Clone)]
struct App {
    graphs: Arc<events::Graphs>,
    assets: Arc<assets::Assets>,
}

#[derive(Debug)]
struct Failure {
    status: StatusCode,
    code: &'static str,
    detail: String,
    params: Option<Value>,
}
type Reply<T> = Result<T, Failure>;

impl Failure {
    fn new(status: StatusCode, code: &'static str, detail: impl ToString) -> Self {
        Self {
            status,
            code,
            detail: detail.to_string(),
            params: None,
        }
    }

    fn invalid(message: impl ToString) -> Self {
        Self::new(StatusCode::BAD_REQUEST, "invalid_request", message)
    }

    fn with_params(mut self, params: Value) -> Self {
        self.params = Some(params);
        self
    }

    fn internal(error: impl std::fmt::Display) -> Self {
        eprintln!("tkll serve: {error}");
        Self::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "Server error. Check the current revision.",
        )
    }
}

impl IntoResponse for Failure {
    fn into_response(self) -> Response {
        // A kernel storage error occurs before publication or when the atomic
        // replacement failed. A failed worker may already have published.
        let rejected = self.status.is_client_error() || self.code == "storage";
        let mut body = json!({"code": self.code, "error": self.detail, "rejected": rejected});
        if let Some(params) = self.params {
            body["params"] = params;
        }
        (self.status, Json(body)).into_response()
    }
}

impl From<tekelili::Error> for Failure {
    fn from(error: tekelili::Error) -> Self {
        let status = match error.code() {
            "revision_conflict" | "input_changed" | "undo_conflict" => StatusCode::CONFLICT,
            "storage" => StatusCode::INTERNAL_SERVER_ERROR,
            _ => StatusCode::UNPROCESSABLE_ENTITY,
        };
        let failure = Self::new(status, error.code(), &error);
        match error {
            tekelili::Error::RevisionConflict { expected, current } => {
                failure.with_params(json!({ "expected": expected, "current": current }))
            }
            tekelili::Error::InputChanged { at, .. } => failure.with_params(json!({ "at": at })),
            tekelili::Error::UndoConflict { id, revision } => {
                failure.with_params(json!({ "id": id, "revision": revision }))
            }
            _ => failure,
        }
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
            .route("/api/history", post(api::history))
            .route("/api/undo/preview", post(api::preview_undo))
            .route("/api/undo", post(api::undo))
            .route("/api/preferences", post(api::preferences))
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
                    eprintln!("Could not launch browser. Open {url} manually ({error})");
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
