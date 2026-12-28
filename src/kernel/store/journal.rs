//! The last snapshot is always available. Optional older diffs share its
//! publication boundary, so a crash cannot leave a separate log out of sync.
use super::{Change, Error, Graph, History, Store};
use crate::kernel::error::Result;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

const MAX_EDITS: u8 = 64;
const MAX_BYTES: usize = 4 * 1024 * 1024;

#[derive(Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Journal {
    pub limit: u8,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reverts: Option<u64>,
    earlier: VecDeque<History>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct Undo {
    pub base_revision: u64,
    pub revision: Option<u64>,
    pub author: Option<String>,
}

impl Undo {
    pub fn latest(base_revision: u64) -> Self {
        Self {
            base_revision,
            revision: None,
            author: None,
        }
    }
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct HistoryRange {
    pub revision: u64,
    pub since: u64,
    pub history_limit: u8,
    pub complete: bool,
    pub entries: Vec<History>,
}

impl Journal {
    pub fn new(limit: u8) -> Result<Option<Self>> {
        ensure!(
            (1..=MAX_EDITS).contains(&limit),
            "history limit must be 1..={MAX_EDITS}"
        );
        Ok((limit > 1).then(|| Self {
            limit,
            reverts: None,
            earlier: VecDeque::new(),
        }))
    }

    // Walk backwards from the trusted previous graph. Check only changed
    // objects, without allocating a full graph for each retained revision.
    pub fn validate(&self, store: &Store) -> Result<()> {
        ensure!(
            (2..=MAX_EDITS).contains(&self.limit) && self.earlier.len() < usize::from(self.limit),
            "invalid history limit"
        );
        let Some(previous) = &store.previous else {
            ensure!(
                self.earlier.is_empty() && self.reverts.is_none(),
                "history without a previous graph"
            );
            return Ok(());
        };
        let mut revision = previous.revision;
        ensure!(
            revision.checked_add(1) == Some(store.current.revision)
                && self.reverts.is_none_or(|r| r > 0 && r <= revision),
            "invalid history head"
        );
        let mut prior = BTreeMap::new();
        for entry in &self.earlier {
            ensure!(
                entry.revision == revision
                    && revision > 0
                    && entry.previous == Some(revision - 1)
                    && !entry.changes.is_empty()
                    && entry.reverts.is_none_or(|r| r > 0 && r < revision),
                "invalid history at revision {revision}"
            );
            let mut seen = BTreeSet::new();
            for Change { id, before, after } in &entry.changes {
                let value = prior
                    .get(id)
                    .copied()
                    .unwrap_or_else(|| previous.items.get(id));
                ensure!(
                    seen.insert(id)
                        && before != after
                        && value == after.as_ref()
                        && before
                            .as_ref()
                            .zip(after.as_ref())
                            .is_none_or(|(old, new)| std::mem::discriminant(&old.body)
                                == std::mem::discriminant(&new.body))
                        && (previous.items.contains_key(id) || previous.retired.contains(id)),
                    "inconsistent history for {id} at revision {revision}"
                );
                prior.insert(id, before.as_ref());
            }
            revision -= 1;
        }
        Ok(())
    }

    fn trim(&mut self) -> Result<()> {
        self.earlier.truncate(usize::from(self.limit - 1));
        let mut remaining = MAX_BYTES;
        for (i, entry) in self.earlier.iter().enumerate() {
            let length = serde_json::to_vec(entry)?.len();
            if length > remaining {
                self.earlier.truncate(i);
                break;
            }
            remaining -= length;
        }
        Ok(())
    }
}

impl Store {
    pub(in crate::kernel) fn history_limit(&self) -> u8 {
        self.journal.as_ref().map_or(1, |j| j.limit)
    }

    pub(super) fn advance_history(
        &mut self,
        limit: Option<u8>,
        reverts: Option<u64>,
    ) -> Result<Option<Journal>> {
        let Some(mut next) = Journal::new(limit.unwrap_or(self.history_limit()))? else {
            return Ok(None);
        };
        next.reverts = reverts;
        if self.previous.is_some() {
            let latest = self.history();
            if let Some(old) = self.journal.take() {
                next.earlier = old.earlier;
            }
            next.earlier.push_front(latest);
            next.trim()?;
        }
        Ok(Some(next))
    }

    fn earlier(&self) -> impl DoubleEndedIterator<Item = &History> {
        self.journal.iter().flat_map(|j| &j.earlier)
    }

    pub(in crate::kernel) fn history_since(&self, since: u64) -> Result<HistoryRange> {
        let revision = self.current.revision;
        ensure!(
            since <= revision,
            "revision {since} is ahead of current revision {revision}"
        );
        let mut entries = Vec::new();
        if since < revision && self.previous.is_some() {
            entries.extend(self.earlier().rev().filter(|h| h.revision > since).cloned());
            entries.push(self.history());
        }
        let complete =
            since == revision || entries.first().is_some_and(|h| h.previous == Some(since));
        Ok(HistoryRange {
            revision,
            since,
            history_limit: self.history_limit(),
            complete,
            entries,
        })
    }

    pub(super) fn revert(&self, target: u64) -> Result<Graph> {
        let previous = self
            .previous
            .as_ref()
            .ok_or_else(|| Error::Invalid("no previous revision".into()))?;
        if target == self.current.revision {
            let mut back = previous.clone();
            back.retired.extend(
                self.current
                    .items
                    .keys()
                    .chain(&self.current.retired)
                    .filter(|id| !back.items.contains_key(*id))
                    .cloned(),
            );
            return Ok(back);
        }
        let entry = self
            .earlier()
            .find(|h| h.revision == target)
            .ok_or_else(|| {
                Error::Invalid(format!("revision {target} is not in retained history"))
            })?;
        // Even an intervening change that restored the exact value is another
        // editor's decision. Do not treat that as permission to overwrite it.
        let affected: BTreeSet<_> = entry.changes.iter().map(|c| &c.id).collect();
        let latest = self.history();
        for newer in std::iter::once(&latest)
            .chain(self.earlier())
            .take_while(|h| h.revision > target)
        {
            if let Some(change) = newer.changes.iter().find(|c| affected.contains(&c.id)) {
                return Err(Error::UndoConflict {
                    id: change.id.clone(),
                    revision: newer.revision,
                });
            }
        }
        let mut back = self.current.clone();
        for change in &entry.changes {
            if let Some(item) = &change.before {
                back.retired.remove(&change.id);
                back.items.insert(change.id.clone(), item.clone());
            } else {
                back.items.remove(&change.id);
                back.retired.insert(change.id.clone());
            }
        }
        // The transaction validates the entire result, including references
        // added later, placement primaries and containment cycles.
        Ok(back)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Body, Item};

    #[test]
    fn oversized_edits_cut_off_the_older_prefix_without_a_gap() {
        let mut log = Journal::new(8).unwrap().unwrap();
        for revision in 1..=3 {
            let name = if revision == 2 {
                "x".repeat(MAX_BYTES)
            } else {
                "small".into()
            };
            log.earlier.push_front(History {
                revision,
                previous: Some(revision - 1),
                author: Some("test".into()),
                reverts: None,
                unchanged_references: vec![],
                changes: vec![Change {
                    id: revision.to_string(),
                    before: None,
                    after: Some(Item {
                        body: Body::Abstraction {
                            name,
                            description: String::new(),
                        },
                        sources: vec![],
                    }),
                }],
            });
        }
        log.trim().unwrap();
        assert_eq!(log.earlier.len(), 1);
        assert_eq!(log.earlier[0].revision, 3);
    }
}
