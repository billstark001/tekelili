use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Component, Path},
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
    // Old anchors contain only the selected text's hash. Never infer their
    // original context from whatever happens to be at that location today.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub file_sha256: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub context_sha256: Option<String>,
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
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

    pub fn validate(&self) -> Result<()> {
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
        ensure!(
            self.file_sha256.is_none() || self.start.is_some(),
            "whole-file source already has a version in sha256"
        );
        ensure!(
            self.context_sha256.is_none() || (self.start.is_some() && self.file_sha256.is_some()),
            "context requires a versioned range"
        );
        for hash in self.file_sha256.iter().chain(&self.context_sha256) {
            ensure!(
                hash.len() == 64 && hash.bytes().all(|b| b.is_ascii_hexdigit()),
                "invalid source digest"
            );
        }
        Ok(())
    }

    fn read(&self, root: &Path, store: &Path) -> Result<Vec<u8>> {
        self.validate()?;
        let path = root.join(&self.path).canonicalize()?;
        let rel = path
            .strip_prefix(root)
            .context("source resolves outside project")?;
        ensure!(
            !rel.iter().any(|p| p == ".tekelili")
                && path != store
                && path != crate::store::lock_path(store)
                && path.is_file(),
            "expected a source file outside graph storage"
        );
        Ok(fs::read(path)?)
    }

    fn selection(&self, lines: &[&str]) -> Result<String> {
        let mut value = lines.join("\n");
        if let Some([l, r]) = self.columns {
            ensure!(value.chars().count() >= r, "column outside line");
            value = value.chars().skip(l - 1).take(r - l + 1).collect();
        }
        Ok(digest(value.as_bytes()))
    }

    fn snapshot(&self, file: &[u8]) -> Result<Self> {
        let mut now = self.clone();
        if let Some(start) = self.start {
            let end = self.end.unwrap_or(start);
            let lines: Vec<_> = std::str::from_utf8(file)?.lines().collect();
            ensure!(start <= lines.len(), "line outside file");
            ensure!(end <= lines.len(), "end outside file");
            now.sha256 = self.selection(&lines[start - 1..end])?;
            now.file_sha256 = Some(digest(file));
            now.context_sha256 = self.context(&lines, start - 1, end - start + 1);
        } else {
            now.sha256 = digest(file);
        }
        Ok(now)
    }

    pub fn capture(&self, root: &Path, store: &Path) -> Result<Self> {
        self.snapshot(&self.read(root, store)?)
    }

    // A write depends on the snapshot used to prepare the new reference,
    // including context and uniqueness elsewhere in the same file.
    pub fn check(&self, root: &Path, store: &Path) -> Result<()> {
        ensure!(
            self.start.is_none() || self.file_sha256.is_some(),
            "{}: missing file version, recapture with tkll anchor",
            self.location()
        );
        let now = self.capture(root, store).with_context(|| self.location())?;
        if now.sha256 != self.sha256 {
            bail!("{}: content changed", self.location());
        }
        ensure!(
            self.file_sha256 == now.file_sha256,
            "{}: file version changed",
            self.location()
        );
        ensure!(
            self.context_sha256.is_none() || self.context_sha256 == now.context_sha256,
            "{}: context changed",
            self.location()
        );
        Ok(())
    }

    // Reading an old reference answers a narrower question than publishing
    // a new one: does the selected range still match at the recorded place?
    pub fn inspect(&self, root: &Path, store: &Path, candidates: bool) -> serde_json::Value {
        use serde_json::json;
        let mut result = json!({"at":self.location(),"matches":false,"problem":null});
        if candidates {
            result["source"] = json!(self);
            result["candidate"] = json!(null);
        }
        let file = match self.read(root, store) {
            Ok(file) => file,
            Err(e) => {
                result["problem"] = json!(format!("{}: {e:#}", self.location()));
                return result;
            }
        };
        let now = self.snapshot(&file);
        if let Some(version) = &self.file_sha256 {
            // The excerpt can still match after unrelated edits or a change
            // to an adjacent heading. Never silently certify its meaning.
            result["fileMatches"] = json!(
                now.as_ref()
                    .is_ok_and(|s| s.file_sha256.as_ref() == Some(version))
            );
            if self.context_sha256.is_some() {
                result["contextMatches"] = json!(
                    now.as_ref()
                        .is_ok_and(|s| s.context_sha256 == self.context_sha256)
                );
            }
        } else if candidates && self.start.is_some() {
            result["warning"] = json!("no saved file version, only the range can be checked");
        }
        match now {
            Ok(s) if s.sha256 == self.sha256 => {
                result["matches"] = json!(true);
                if result["contextMatches"] == false {
                    result["warning"] = json!("surrounding lines changed, verify attribution");
                } else if result["fileMatches"] == false {
                    result["warning"] = json!("file version changed outside the selected range");
                }
                return result;
            }
            Ok(_) => result["problem"] = json!(format!("{}: content changed", self.location())),
            Err(e) => result["problem"] = json!(format!("{}: {e:#}", self.location())),
        }
        if candidates {
            match self.candidate(&file) {
                Ok(candidate) => {
                    result["reason"] = json!("unique exact range with matching context");
                    result["candidateAt"] = json!(candidate.location());
                    result["candidate"] = json!(candidate);
                }
                Err(e) => result["reason"] = json!(e.to_string()),
            }
        }
        result
    }

    fn candidate(&self, file: &[u8]) -> Result<Self> {
        let start = self.start.context("whole file changed")?;
        let expected = self
            .context_sha256
            .as_ref()
            .context("no saved usable context")?;
        let lines: Vec<_> = std::str::from_utf8(file)?.lines().collect();
        let length = self.end.unwrap_or(start) - start + 1;
        ensure!(length <= lines.len(), "no matching context");
        let mut hit = None;
        for (i, window) in lines.windows(length).enumerate() {
            if self.context(&lines, i, length).as_ref() == Some(expected)
                && self.selection(window).is_ok_and(|hash| hash == self.sha256)
            {
                ensure!(hit.is_none(), "ambiguous context");
                hit = Some(i + 1);
            }
        }
        let new_start = hit.context("no matching context")?;
        let mut candidate = self.clone();
        candidate.start = Some(new_start);
        candidate.end = self.end.map(|_| new_start + length - 1);
        candidate.file_sha256 = Some(digest(file));
        Ok(candidate)
    }

    pub fn matches(&self, query: &str) -> bool {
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
