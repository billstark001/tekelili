use super::{Error, Workspace, error::Result};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    cell::OnceCell,
    collections::BTreeMap,
    fs::File,
    io::Read,
    path::{Component, Path},
    str::Utf8Error,
    sync::Mutex,
    thread,
};

/// A file or UTF-8 excerpt. Lines and columns are one-based and inclusive.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub path: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub start: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub end: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub columns: Option<[usize; 2]>,
    pub sha256: String,
    // A selected range can be checked independently of its file baseline.
    // Never infer a missing baseline from the current working tree.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub file_sha256: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub context_sha256: Option<String>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Evidence<'a> {
    pub at: String,
    pub matches: bool,
    pub problem: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub problem_code: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub file_matches: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub context_matches: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub warning: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub warning_code: Option<&'static str>,
    #[serde(flatten)]
    pub relocation: Option<Relocation<'a>>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Relocation<'a> {
    pub source: &'a Source,
    pub candidate: Option<Source>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub candidate_at: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reason_code: Option<&'static str>,
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

// Only one file is kept in memory, even for a whole-graph inspection.
struct FileView<'a> {
    bytes: &'a [u8],
    sha256: String,
    lines: OnceCell<std::result::Result<Vec<&'a str>, Utf8Error>>,
}

impl<'a> FileView<'a> {
    fn new(bytes: &'a [u8]) -> Self {
        Self {
            bytes,
            sha256: digest(bytes),
            lines: OnceCell::new(),
        }
    }

    fn lines(&self) -> std::result::Result<&[&'a str], &Utf8Error> {
        self.lines
            .get_or_init(|| std::str::from_utf8(self.bytes).map(|text| text.lines().collect()))
            .as_deref()
    }
}

// Group a single operation's sources by path and restore the original order.
// No file data survives into a subsequent call, especially preview -> commit.
fn by_file<'a, T: Send>(
    workspace: &Workspace,
    sources: impl IntoIterator<Item = &'a Source>,
    visit: impl Fn(&'a Source, std::result::Result<&FileView<'_>, &Error>) -> T + Sync,
) -> Vec<T> {
    let mut groups = BTreeMap::<_, Vec<_>>::new();
    let mut results = Vec::new();
    for source in sources {
        groups
            .entry(&source.path)
            .or_default()
            .push((results.len(), source));
        results.push(None);
    }
    let results = Mutex::new(results);
    let groups: Vec<_> = groups.into_values().collect();
    let process = |groups: &[Vec<(usize, &'a Source)>]| {
        for group in groups {
            let input = group[0].1.open(workspace);
            // Keep a single file's bytes live at a time, even for large inputs.
            let mut results = results.lock().unwrap();
            let bytes = input.and_then(read);
            let file = bytes.as_ref().map(|data| FileView::new(data));
            for &(i, source) in group {
                results[i] = Some(visit(source, file.as_ref().map_err(|&error| error)));
            }
        }
    };
    // Directory traversal and validating handle identities can dominate
    // a large inspection. Overlap opens on neighboring paths. Count files
    // rather than anchors so a heavily cited file doesn't spawn any threads.
    const FILES_PER_WORKER: usize = 32;
    const MAX_WORKERS: usize = 8;
    let workers = (groups.len() / FILES_PER_WORKER).min(MAX_WORKERS);
    if workers < 2 {
        process(&groups);
    } else {
        thread::scope(|scope| {
            let mut chunks = groups.chunks(groups.len().div_ceil(workers));
            let first = chunks.next().unwrap();
            for chunk in chunks {
                if thread::Builder::new()
                    .spawn_scoped(scope, move || process(chunk))
                    .is_err()
                {
                    process(chunk);
                }
            }
            process(first);
        });
    }
    results
        .into_inner()
        .unwrap()
        .into_iter()
        .map(Option::unwrap)
        .collect()
}

fn read(mut file: File) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)?;
    Ok(bytes)
}

pub(super) fn inspect_sources<'a>(
    workspace: &Workspace,
    sources: impl IntoIterator<Item = &'a Source>,
    candidates: bool,
) -> Vec<Evidence<'a>> {
    by_file(workspace, sources, |source, file| {
        source.inspect(file, candidates)
    })
}

pub(super) fn check_inputs(workspace: &Workspace, inputs: &[Source]) -> Result<()> {
    for source in inputs {
        source.validate()?;
    }
    by_file(workspace, inputs, |source, file| source.check(file))
        .into_iter()
        .collect()
}

impl Source {
    // The excerpt hash covers every selected character. Also bind the full
    // first line (including any unselected columns) and the adjacent lines.
    // The same function is used to capture, scan and verify a candidate.
    fn context(&self, lines: &[&str], first: usize, length: usize) -> Option<String> {
        let before = lines[first.checked_sub(1)?];
        let after = lines.get(first + length).copied();
        if let Some(after) = after
            && before
                .chars()
                .chain(after.chars())
                .any(|c| c.is_alphanumeric() || c == '_')
        {
            return Some(digest([before, lines[first], after].join("\n").as_bytes()));
        }
        // A common Markdown paragraph has only blanks around it. In the
        // narrow "heading, blank, passage" case retain the exact title as
        // a hint. No Markdown import or inference of section ownership.
        if !self.path.to_ascii_lowercase().ends_with(".md")
            || !before.trim().is_empty()
            || after.is_some_and(|s| !s.trim().is_empty())
        {
            return None;
        }
        let title = lines[first.checked_sub(2)?];
        let rest = title.trim_start_matches('#');
        if !(1..=6).contains(&(title.len() - rest.len()))
            || !rest.starts_with(' ')
            || rest.trim().is_empty()
        {
            return None;
        }
        Some(digest(
            [title, before, lines[first], after.unwrap_or("")]
                .join("\n")
                .as_bytes(),
        ))
    }

    pub fn location(&self) -> String {
        let mut s = self.path.clone();
        if let Some(lo) = self.start {
            s.push_str(&format!(":{lo}"));
            if let Some(hi) = self.end.filter(|&hi| hi != lo) {
                s.push_str(&format!("-{hi}"));
            }
            if let Some([l, r]) = self.columns {
                s.push_str(&format!(":{l}-{r}"));
            }
        }
        s
    }

    fn validate_range(&self) -> Result<()> {
        #[cfg(windows)]
        ensure!(
            !self.path.contains(':')
                && !self.path.split(['/', '\\']).any(|p| {
                    p.eq_ignore_ascii_case(".tekelili") || (p != "." && p.ends_with([' ', '.']))
                }),
            "require project-relative source outside .tekelili"
        );
        ensure!(
            !self.path.is_empty()
                && Path::new(&self.path)
                    .components()
                    .all(|c| matches!(c,Component::Normal(p) if p!=".tekelili")),
            "require project-relative source outside .tekelili"
        );
        ensure!(
            self.start != Some(0)
                && self
                    .end
                    .is_none_or(|end| self.start.is_some_and(|start| end >= start)),
            "invalid line range"
        );
        if let Some([l, r]) = self.columns {
            ensure!(
                self.start.is_some() && self.end.or(self.start) == self.start && l > 0 && r >= l,
                "columns require a single line, 1 <= start <= end"
            );
        }
        Ok(())
    }

    pub fn validate(&self) -> Result<()> {
        self.validate_range()?;
        ensure!(
            self.file_sha256.is_none() || self.start.is_some(),
            "whole-file source already has a version in sha256"
        );
        ensure!(
            self.context_sha256.is_none() || (self.start.is_some() && self.file_sha256.is_some()),
            "context requires a versioned range"
        );
        for hash in std::iter::once(&self.sha256)
            .chain(&self.file_sha256)
            .chain(&self.context_sha256)
        {
            ensure!(
                hash.len() == 64 && hash.bytes().all(|b| b.is_ascii_hexdigit()),
                "invalid source digest at {} (expected 64 hexadecimal characters)",
                self.location()
            );
        }
        Ok(())
    }

    fn open(&self, workspace: &Workspace) -> Result<File> {
        self.validate_range()?;
        #[cfg(windows)]
        {
            Ok(workspace.open_source(&self.path)?)
        }
        #[cfg(not(windows))]
        self.open_path(workspace)
    }

    #[cfg(not(windows))]
    fn open_path(&self, workspace: &Workspace) -> Result<File> {
        let root = workspace.root();
        let path = root.join(&self.path).canonicalize()?;
        let rel = path
            .strip_prefix(root)
            .map_err(|_| Error::Invalid("source resolves outside project".into()))?;
        ensure!(
            !rel.iter().any(|p| p == ".tekelili")
                && path != workspace.graph_path()
                && path != workspace.lock_path()
                && path.is_file(),
            "expected a source file outside graph storage"
        );
        Ok(File::open(path)?)
    }

    fn selection(&self, lines: &[&str]) -> Result<String> {
        let mut value = lines.join("\n");
        if let Some([l, r]) = self.columns {
            ensure!(value.chars().count() >= r, "column outside line");
            value = value.chars().skip(l - 1).take(r - l + 1).collect();
        }
        Ok(digest(value.as_bytes()))
    }

    /// Recalculate exactly the same digests as anchor capture, without opening
    /// a path. The caller can pin a file handle and display the verified bytes.
    pub fn capture_bytes(&self, file: &[u8]) -> Result<Self> {
        self.validate()?;
        self.capture_view(&FileView::new(file))
    }

    fn capture_view(&self, file: &FileView<'_>) -> Result<Self> {
        let mut now = self.clone();
        if let Some(start) = self.start {
            let end = self.end.unwrap_or(start);
            let lines = file.lines().map_err(|e| Error::Invalid(e.to_string()))?;
            ensure!(start <= lines.len(), "line outside file");
            ensure!(end <= lines.len(), "end outside file");
            now.sha256 = self.selection(&lines[start - 1..end])?;
            now.file_sha256 = Some(file.sha256.clone());
            now.context_sha256 = self.context(lines, start - 1, end - start + 1);
        } else {
            now.sha256.clone_from(&file.sha256);
        }
        Ok(now)
    }

    pub(super) fn capture(&self, workspace: &Workspace) -> Result<Self> {
        let file = self.open(workspace)?;
        self.capture_view(&FileView::new(&read(file)?))
    }

    fn check(&self, file: std::result::Result<&FileView<'_>, &Error>) -> Result<()> {
        let changed = |reason: String| Error::InputChanged {
            at: self.location(),
            reason,
        };
        if self.start.is_some() && self.file_sha256.is_none() {
            return Err(changed("missing file version".into()));
        }
        let file = file.map_err(|e| changed(e.to_string()))?;
        let now = self
            .capture_view(file)
            .map_err(|e| changed(e.to_string()))?;
        if !now.sha256.eq_ignore_ascii_case(&self.sha256) {
            return Err(changed("content changed".into()));
        }
        if !self.file_version_matches(&now) {
            return Err(changed("file version changed".into()));
        }
        if !self.context_matches(&now) {
            return Err(changed("context changed".into()));
        }
        Ok(())
    }

    // A read can verify a selected range without certifying the entire file.
    fn inspect(
        &self,
        file: std::result::Result<&FileView<'_>, &Error>,
        candidates: bool,
    ) -> Evidence<'_> {
        let mut result = Evidence {
            at: self.location(),
            matches: false,
            problem: None,
            problem_code: None,
            file_matches: None,
            context_matches: None,
            warning: None,
            warning_code: None,
            relocation: candidates.then_some(Relocation {
                source: self,
                candidate: None,
                candidate_at: None,
                reason: None,
                reason_code: None,
            }),
        };
        let file = match file {
            Ok(file) => file,
            Err(e) => {
                result.problem = Some(format!("{}: {e}", result.at));
                result.problem_code = Some("source_unavailable");
                return result;
            }
        };
        let now = self.capture_view(file);
        if let Some(version) = &self.file_sha256 {
            result.file_matches = Some(version.eq_ignore_ascii_case(&file.sha256));
            if self.context_sha256.is_some() {
                result.context_matches = Some(now.as_ref().is_ok_and(|s| self.context_matches(s)));
            }
        } else if self.start.is_some() {
            result.warning = Some("no saved file version, only the range can be checked");
            result.warning_code = Some("missing_version");
        }
        match now {
            Ok(s) if s.sha256.eq_ignore_ascii_case(&self.sha256) => {
                result.matches = true;
                if result.context_matches == Some(false) {
                    result.warning = Some("surrounding lines changed, verify attribution");
                    result.warning_code = Some("context_changed");
                } else if result.file_matches == Some(false) {
                    result.warning = Some("file version changed outside the selected range");
                    result.warning_code = Some("file_changed");
                }
                return result;
            }
            Ok(_) => {
                result.problem = Some(format!("{}: content changed", result.at));
                result.problem_code = Some("source_changed");
            }
            Err(e) => {
                result.problem = Some(format!("{}: {e}", result.at));
                result.problem_code = Some("source_out_of_range");
            }
        }
        if let Some(relocation) = &mut result.relocation {
            match self.candidate(file) {
                Ok(candidate) => {
                    relocation.reason = Some("unique exact range with matching context".into());
                    relocation.reason_code = Some("unique_candidate");
                    relocation.candidate_at = Some(candidate.location());
                    relocation.candidate = Some(candidate);
                }
                Err((code, message)) => {
                    relocation.reason_code = Some(code);
                    relocation.reason = Some(message.into());
                }
            }
        }
        result
    }

    fn candidate(
        &self,
        file: &FileView<'_>,
    ) -> std::result::Result<Self, (&'static str, &'static str)> {
        let start = self
            .start
            .ok_or(("whole_file_changed", "whole file changed"))?;
        let expected = self
            .context_sha256
            .as_ref()
            .ok_or(("missing_context", "no saved usable context"))?;
        let lines = file
            .lines()
            .map_err(|_| ("invalid_utf8", "invalid UTF-8 in source"))?;
        let length = self.end.unwrap_or(start) - start + 1;
        let mut hit = None;
        for (i, window) in lines.windows(length).enumerate() {
            if self
                .context(lines, i, length)
                .is_some_and(|hash| hash.eq_ignore_ascii_case(expected))
                && self
                    .selection(window)
                    .is_ok_and(|hash| hash.eq_ignore_ascii_case(&self.sha256))
            {
                if hit.is_some() {
                    return Err(("ambiguous_context", "ambiguous context"));
                }
                hit = Some(i + 1);
            }
        }
        let new_start = hit.ok_or(("no_match", "no matching context"))?;
        let mut candidate = self.clone();
        candidate.start = Some(new_start);
        candidate.end = self.end.map(|_| new_start + length - 1);
        candidate.file_sha256 = Some(file.sha256.clone());
        Ok(candidate)
    }

    /// A whole-file capture already covers the file in its selection digest.
    /// A range must have its own saved baseline to verify adjacent lines.
    pub fn file_version_matches(&self, captured: &Self) -> bool {
        if self.start.is_none() {
            return self.sha256.eq_ignore_ascii_case(&captured.sha256);
        }
        self.file_sha256
            .as_ref()
            .zip(captured.file_sha256.as_ref())
            .is_some_and(|(expected, actual)| expected.eq_ignore_ascii_case(actual))
    }

    /// Check the additional context constraint only when one was recorded.
    pub fn context_matches(&self, captured: &Self) -> bool {
        self.context_sha256.as_ref().is_none_or(|expected| {
            captured
                .context_sha256
                .as_ref()
                .is_some_and(|actual| expected.eq_ignore_ascii_case(actual))
        })
    }

    pub(super) fn matches(&self, query: &str) -> bool {
        // Accept both a point and the inclusive ranges printed by location().
        fn bounds(s: &str) -> Option<(usize, usize)> {
            let (left, right) = s.split_once('-').unwrap_or((s, s));
            let a = left.parse().ok()?;
            let b = right.parse().ok()?;
            (a > 0 && b >= a).then_some((a, b))
        }

        let path = Path::new(&self.path);
        if Path::new(query) == path {
            return true;
        }
        let Some((pos, _)) = query
            .match_indices(':')
            .find(|(i, _)| Path::new(&query[..*i]) == path)
        else {
            return false;
        };
        let range = &query[pos + 1..];
        let (lines, cols) = range
            .split_once(':')
            .map_or((range, None), |(l, c)| (l, Some(c)));
        let Some((first, last)) = bounds(lines) else {
            return false;
        };
        if self
            .start
            .is_some_and(|lo| last < lo || first > self.end.unwrap_or(lo))
        {
            return false;
        }
        cols.is_none_or(|cols| {
            first == last
                && bounds(cols).is_some_and(|(left, right)| {
                    self.columns.is_none_or(|[a, b]| right >= a && left <= b)
                })
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn large_checks_keep_input_order_and_reopen_sources_on_each_pass() {
        let root = tempfile::tempdir().unwrap();
        let workspace = Workspace::open(root.path(), None).unwrap();
        let mut sources = Vec::new();
        for i in (0..80).rev() {
            let path = format!("d{}/file{i}", i % 5);
            let file = root.path().join(&path);
            fs::create_dir_all(file.parent().unwrap()).unwrap();
            fs::write(&file, format!("line {i}")).unwrap();
            sources.push(workspace.anchor(path, None, None, None).unwrap());
        }
        sources.push(sources[0].clone());
        check_inputs(&workspace, &sources).unwrap();
        fs::write(root.path().join(&sources[0].path), "edited").unwrap();
        fs::remove_file(root.path().join(&sources[1].path)).unwrap();

        let checks = inspect_sources(&workspace, &sources, true);
        assert_eq!(checks.len(), sources.len());
        for (i, (check, source)) in checks.iter().zip(&sources).enumerate() {
            assert_eq!(check.at, source.path);
            let problem = match i {
                0 | 80 => Some("source_changed"),
                1 => Some("source_unavailable"),
                _ => None,
            };
            assert_eq!(check.problem_code, problem);
            assert_eq!(check.matches, problem.is_none());
        }
        let Err(Error::InputChanged { at, .. }) = check_inputs(&workspace, &sources) else {
            panic!("input edits must invalidate the batch");
        };
        assert_eq!(at, sources[0].path);
    }

    #[test]
    fn interleaved_references_reuse_one_file_view_only_inside_the_current_operation() {
        let root = tempfile::tempdir().unwrap();
        let workspace = Workspace::open(root.path(), None).unwrap();
        let file = root.path().join("first");
        fs::write(&file, "before\nline\nsecond\nafter\n").unwrap();
        fs::write(root.path().join("other"), "other").unwrap();
        let line = workspace
            .anchor("first".into(), Some(2), None, None)
            .unwrap();
        let whole = workspace.anchor("other".into(), None, None, None).unwrap();
        let next = workspace
            .anchor("first".into(), Some(3), None, None)
            .unwrap();
        let refs = [&line, &whole, &next];
        let observed = by_file(&workspace, refs, |source, data| {
            if source == &line {
                fs::write(&file, "before\nline\nchanged\nafter\n").unwrap();
            }
            source.capture_view(data.unwrap()).unwrap()
        });
        assert_eq!(observed.iter().collect::<Vec<_>>(), refs);
        let checks = inspect_sources(&workspace, refs, false);
        assert_eq!(checks[0].warning_code, Some("context_changed"));
        assert!(checks[1].matches);
        assert_eq!(checks[2].problem_code, Some("source_changed"));
    }
}
