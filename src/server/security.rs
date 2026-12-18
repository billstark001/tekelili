use super::{Failure, Reply};
use axum::{
    extract::{Request, State},
    http::{HeaderMap, Method, StatusCode as Code, header},
    middleware::Next,
    response::{IntoResponse, Response},
};
use tekelili::Workspace;

const CSP: &str = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

fn unique<'a>(headers: &'a HeaderMap, key: &str) -> Option<&'a str> {
    let mut values = headers.get_all(key).iter();
    let value = values.next()?.to_str().ok()?;
    values.next().is_none().then_some(value)
}

fn validate(host: &str, request: &Request) -> Reply<()> {
    let headers = request.headers();
    if unique(headers, "host") != Some(host) {
        return Err(Failure::new(
            Code::FORBIDDEN,
            "forbidden",
            "Unexpected Host",
        ));
    }
    let post = request.method() == Method::POST;
    if (post || headers.contains_key(header::ORIGIN))
        && unique(headers, "origin") != Some(&format!("http://{host}"))
    {
        return Err(Failure::new(
            Code::FORBIDDEN,
            "forbidden",
            "Unexpected Origin",
        ));
    }
    if post {
        if !unique(headers, "content-type").is_some_and(|s| {
            s.split(';')
                .next()
                .is_some_and(|m| m.trim().eq_ignore_ascii_case("application/json"))
        }) {
            return Err(Failure::new(
                Code::UNSUPPORTED_MEDIA_TYPE,
                "invalid_request",
                "Expected application/json",
            ));
        }
        let size = unique(headers, "content-length")
            .and_then(|s| s.parse::<usize>().ok())
            .filter(|_| !headers.contains_key(header::TRANSFER_ENCODING))
            .ok_or_else(|| Failure::invalid("Expected a valid Content-Length"))?;
        if size > 1024 * 1024 {
            return Err(Failure::new(
                Code::PAYLOAD_TOO_LARGE,
                "request_too_large",
                "Request exceeds 1 MiB",
            ));
        }
    }
    Ok(())
}

pub(super) async fn guard(State(host): State<String>, request: Request, next: Next) -> Response {
    let mut response = match validate(&host, &request) {
        Err(err) => err.into_response(),
        Ok(()) => next.run(request).await,
    };
    let headers = response.headers_mut();
    headers.insert(header::CACHE_CONTROL, "no-store".parse().unwrap());
    headers.insert(header::CONTENT_SECURITY_POLICY, CSP.parse().unwrap());
    headers.insert(header::X_CONTENT_TYPE_OPTIONS, "nosniff".parse().unwrap());
    headers.insert(
        "cross-origin-resource-policy",
        "same-origin".parse().unwrap(),
    );
    response
}

pub(super) fn instance(headers: &HeaderMap, current: &str) -> Reply<()> {
    let id = unique(headers, "x-tkll-instance")
        .ok_or_else(|| Failure::invalid("Missing service instance"))?;
    if id != current {
        return Err(Failure::new(
            Code::CONFLICT,
            "instance_changed",
            "The local service restarted",
        ));
    }
    Ok(())
}

pub(super) fn generation(headers: &HeaderMap) -> Reply<u64> {
    unique(headers, "x-tkll-generation")
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| Failure::invalid("Expected graph generation"))
}

// Pin each directory while descending. Check the file actually opened, then
// hash and display the very same bounded read, even if the path is replaced.
#[cfg(unix)]
fn open_source(workspace: &Workspace, name: &str) -> Reply<std::fs::File> {
    use rustix::fs::{Mode, OFlags, open, openat};
    use std::{fs::File, os::unix::fs::MetadataExt};
    const FLAGS: OFlags = OFlags::RDONLY
        .union(OFlags::NOFOLLOW)
        .union(OFlags::CLOEXEC);
    let mut parts: Vec<_> = name.split('/').collect();
    if parts
        .iter()
        .any(|s| matches!(*s, "" | "." | "..") || s.eq_ignore_ascii_case(".tekelili"))
    {
        return Err(denied());
    }
    let file = parts.pop().ok_or_else(denied)?;
    let mut dir =
        open(workspace.root(), FLAGS | OFlags::DIRECTORY, Mode::empty()).map_err(|_| denied())?;
    for part in parts {
        dir = openat(dir, part, FLAGS | OFlags::DIRECTORY, Mode::empty()).map_err(|_| denied())?;
    }
    let input = File::from(
        openat(dir, file, FLAGS | OFlags::NONBLOCK, Mode::empty()).map_err(|_| denied())?,
    );
    let info = input.metadata().map_err(|_| denied())?;
    if !info.is_file() || info.nlink() != 1 {
        return Err(denied());
    }
    for path in [workspace.graph_path(), &workspace.lock_path()] {
        match path.metadata() {
            Ok(store) if (store.dev(), store.ino()) == (info.dev(), info.ino()) => {
                return Err(denied());
            }
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(denied()),
            _ => (),
        }
    }
    Ok(input)
}

fn denied() -> Failure {
    Failure::new(
        Code::FORBIDDEN,
        "source_forbidden",
        "Expected a regular unlinked workspace file",
    )
}

#[cfg(any(unix, windows))]
pub(super) fn read(workspace: &Workspace, name: &str) -> Reply<Vec<u8>> {
    use std::io::Read;
    const LIMIT: u64 = 2 * 1024 * 1024;
    #[cfg(unix)]
    let input = open_source(workspace, name)?;
    #[cfg(windows)]
    let input = workspace.open_source(name).map_err(|_| denied())?;
    let mut bytes = Vec::new();
    input
        .take(LIMIT + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| denied())?;
    if bytes.len() as u64 > LIMIT {
        return Err(Failure::new(
            Code::PAYLOAD_TOO_LARGE,
            "source_too_large",
            "Source file exceeds 2 MiB",
        ));
    }
    if bytes.contains(&0) {
        return Err(Failure::new(
            Code::UNSUPPORTED_MEDIA_TYPE,
            "binary_source",
            "Cannot display a binary file",
        ));
    }
    Ok(bytes)
}

#[cfg(not(any(unix, windows)))]
pub(super) fn read(_: &Workspace, _: &str) -> Reply<Vec<u8>> {
    Err(Failure::new(
        Code::FORBIDDEN,
        "source_forbidden",
        "Source viewer unavailable on this platform",
    ))
}
