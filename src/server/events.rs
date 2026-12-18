//! The graph file is authoritative. The mutex serializes cache refreshes only.
//! Reads and edits hold an immutable snapshot, never the cache lock.
use super::{App, Failure, Reply};
use anyhow::{Context, Result};
use axum::{
    extract::State,
    http::StatusCode,
    response::{
        IntoResponse, Sse,
        sse::{Event, KeepAlive},
    },
};
use notify::{RecursiveMode, Watcher};
use serde_json::json;
use std::{
    convert::Infallible,
    path::Path,
    sync::{Arc, Mutex},
    time::{Duration, SystemTime},
};
use tekelili::{Snapshot, Workspace};
use tokio::sync::{Notify, watch};
use tokio_stream::{StreamExt, wrappers::WatchStream};

#[derive(Clone, Copy, PartialEq)]
struct Notice {
    revision: u64,
    generation: u64,
    available: bool,
}

#[derive(PartialEq)]
struct Stamp {
    modified: SystemTime,
    length: u64,
    #[cfg(unix)]
    identity: (u64, u64, i64, i64),
    #[cfg(windows)]
    identity: (u64, u64),
}

fn stamp(path: &Path) -> Option<Stamp> {
    #[cfg(unix)]
    use std::os::unix::fs::MetadataExt;
    #[cfg(not(windows))]
    let info = path.metadata().ok()?;
    #[cfg(windows)]
    let (info, identity) = {
        // A checkout can replace the graph with one of the same time and size.
        let file = std::fs::File::open(path).ok()?;
        let id = winapi_util::file::information(&file).ok()?;
        (
            file.metadata().ok()?,
            (id.volume_serial_number(), id.file_index()),
        )
    };
    Some(Stamp {
        modified: info.modified().ok()?,
        length: info.len(),
        #[cfg(unix)]
        identity: (info.dev(), info.ino(), info.ctime(), info.ctime_nsec()),
        #[cfg(windows)]
        identity,
    })
}

struct Cache {
    stamp: Option<Stamp>,
    current: Option<Arc<Snapshot>>,
    notice: Notice,
}

pub(super) struct Graphs {
    pub workspace: Workspace,
    pub instance: String,
    cache: Mutex<Cache>,
    changes: watch::Sender<Notice>,
}

impl Graphs {
    pub fn start(workspace: Workspace) -> Result<Arc<Self>> {
        let notice = Notice {
            generation: 0,
            revision: 0,
            available: false,
        };
        let signal = Arc::new(Notify::new());
        let changed = signal.clone();
        let graph = workspace.graph_path().to_owned();
        let parent = graph.parent().context("invalid graph path")?.to_owned();
        let mut watcher =
            notify::recommended_watcher(move |event: notify::Result<notify::Event>| {
                if event.is_err() || event.is_ok_and(|e| e.paths.contains(&graph)) {
                    changed.notify_one();
                }
            })?;
        watcher
            .watch(&parent, RecursiveMode::NonRecursive)
            .with_context(|| format!("watch {} (initialize with tkll init)", parent.display()))?;
        let mut instance = [0u8; 16];
        getrandom::fill(&mut instance)?;
        let graphs = Arc::new(Self {
            workspace,
            // Generation numbers are only ordered within a single server process.
            instance: format!("{:032x}", u128::from_ne_bytes(instance)),
            cache: Mutex::new(Cache {
                stamp: None,
                current: None,
                notice,
            }),
            changes: watch::channel(notice).0,
        });
        let _ = graphs.current(None);
        tokio::spawn(graphs.clone().observe(watcher, signal));
        Ok(graphs)
    }

    async fn observe(self: Arc<Self>, _watcher: notify::RecommendedWatcher, signal: Arc<Notify>) {
        loop {
            tokio::select! {
                _ = signal.notified() => tokio::time::sleep(Duration::from_millis(40)).await,
                _ = tokio::time::sleep(Duration::from_secs(3)) => (),
            }
            let graphs = self.clone();
            if let Err(err) = tokio::task::spawn_blocking(move || {
                let _ = graphs.current(None);
            })
            .await
            {
                eprintln!("tkll serve: {err}");
            }
        }
    }

    pub fn current(&self, expected: Option<u64>) -> Reply<(Arc<Snapshot>, u64)> {
        let mut cache = self.cache.lock().map_err(Failure::internal)?;
        let stamp = stamp(self.workspace.graph_path());
        if stamp != cache.stamp || cache.current.is_none() {
            // Record the stamp from BEFORE the read. A concurrent replacement
            // must cause another read, never stamp an old snapshot as current.
            let result = self.workspace.snapshot();
            let old = cache.notice;
            let mut next = old;
            next.available = result.is_ok();
            if let Ok(snapshot) = &result {
                next.revision = snapshot.revision();
                if next.revision < old.revision
                    || (next.revision == old.revision
                        && cache
                            .current
                            .as_ref()
                            .is_some_and(|s| !s.same_graph(snapshot)))
                {
                    next.generation += 1;
                }
            } else if old.available {
                next.generation += 1;
            }
            cache.stamp = stamp;
            cache.notice = next;
            cache.current = None;
            if next != old {
                self.changes.send_replace(next);
            }
            let snapshot = result
                .map_err(|error| Failure::new(StatusCode::CONFLICT, "graph_unavailable", error))?;
            cache.current = Some(Arc::new(snapshot));
        }
        if expected.is_some_and(|value| value != cache.notice.generation) {
            return Err(Failure::new(
                StatusCode::CONFLICT,
                "graph_replaced",
                "The graph changed. Review the latest snapshot.",
            ));
        }
        Ok((
            cache.current.clone().expect("loaded graph"),
            cache.notice.generation,
        ))
    }
}

pub(super) async fn subscribe(State(app): State<App>) -> Reply<impl IntoResponse> {
    let graphs = app.graphs;
    let instance = graphs.instance.clone();
    let receiver = tokio::task::spawn_blocking(move || {
        let _ = graphs.current(None);
        graphs.changes.subscribe()
    })
    .await
    .map_err(Failure::internal)?;
    let stream = WatchStream::new(receiver).map(move |notice| {
        Ok::<_, Infallible>(
            Event::default()
                .event("revision")
                .id(notice.revision.to_string())
                .json_data(json!({
                    "instance": instance,
                    "generation": notice.generation,
                    "revision": notice.revision,
                    "available": notice.available,
                }))
                .expect("serializable revision"),
        )
    });
    Ok(Sse::new(stream).keep_alive(KeepAlive::default()))
}
