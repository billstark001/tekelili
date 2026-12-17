use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Component, Path},
};

/// A UTF-8 line or file. Lines and columns are one-based and inclusive.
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
}

impl Source {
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
        Ok(())
    }

    pub fn digest(&self, root: &Path, store: &Path) -> Result<String> {
        self.validate()?;
        let path = root.join(&self.path).canonicalize()?;
        let rel = path
            .strip_prefix(root)
            .context("source resolves outside project")?;
        ensure!(
            !rel.iter().any(|p| p == ".tekelili") && path != store && path.is_file(),
            "expected a source file outside graph storage"
        );
        let file = fs::read(path)?;
        let hash = if let Some(start) = self.start {
            let end = self.end.unwrap_or(start);
            let mut lines = std::str::from_utf8(&file)?
                .lines()
                .skip(start - 1)
                .take(end - start + 1);
            let mut value = lines.next().context("line outside file")?.to_owned();
            for _ in start..end {
                value.push('\n');
                value.push_str(lines.next().context("end outside file")?);
            }
            if let Some([l, r]) = self.columns {
                ensure!(value.chars().count() >= r, "column outside line");
                value = value.chars().skip(l - 1).take(r - l + 1).collect();
            }
            Sha256::digest(value.as_bytes())
        } else {
            Sha256::digest(&file)
        };
        Ok(format!("{hash:x}"))
    }

    pub fn check(&self, root: &Path, store: &Path) -> Result<()> {
        if self.digest(root, store).with_context(|| self.location())? != self.sha256 {
            bail!("{}: content changed", self.location());
        }
        Ok(())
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
