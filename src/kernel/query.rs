use super::{Body::*, Evidence, Item, Predicate, Snapshot, error::Result, source::inspect_sources};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet, HashMap, VecDeque};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Direction {
    Both,
    Incoming,
    Outgoing,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Check<'a> {
    pub id: &'a str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source_index: Option<usize>,
    #[serde(flatten)]
    pub evidence: Evidence<'a>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Selection<'a> {
    pub revision: u64,
    pub items: BTreeMap<&'a str, &'a Item>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub matches: Option<BTreeSet<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note_checks: Option<BTreeMap<&'a str, Vec<Evidence<'a>>>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub distance: Option<BTreeMap<&'a str, usize>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub truncated: Option<bool>,
}

impl Snapshot {
    pub fn checks(&self) -> Vec<Check<'_>> {
        self.inspect(None, true)
    }

    pub fn status(&self, id: Option<&str>, candidates: bool) -> Result<Vec<Check<'_>>> {
        if let Some(id) = id {
            ensure!(self.items().contains_key(id), "unknown id {id}");
        }
        Ok(self.inspect(id, candidates))
    }

    fn inspect(&self, id: Option<&str>, candidates: bool) -> Vec<Check<'_>> {
        let items = self
            .items()
            .iter()
            .filter(|(key, _)| id.is_none_or(|i| i == *key));
        let sources = items.clone().flat_map(|(_, item)| &item.sources);
        let evidence = inspect_sources(&self.workspace, sources, candidates);
        items
            .flat_map(|(id, item)| (0..item.sources.len()).map(move |index| (id, index)))
            .zip(evidence)
            .map(|((id, index), evidence)| Check {
                id,
                source_index: candidates.then_some(index),
                evidence,
            })
            .collect()
    }

    fn result(&self, mut ids: BTreeSet<String>, context: bool) -> Selection<'_> {
        // Return an edge's endpoints and the notes on all selected objects in one read.
        if context {
            // A note can point at an edge. Resolve it before collecting endpoints.
            let targets: Vec<_> = ids
                .iter()
                .filter_map(|id| match &self.items()[id].body {
                    Placement { target, .. } | Annotation { target, .. } => Some(target.clone()),
                    _ => None,
                })
                .collect();
            ids.extend(targets);
            let mut endpoints = Vec::new();
            for id in &ids {
                if let Relation { from, to, .. } = &self.items()[id].body {
                    endpoints.extend([from.clone(), to.clone()]);
                }
            }
            ids.extend(endpoints);
            for (id, item) in self.items() {
                if let Annotation { target, .. } = &item.body
                    && ids.contains(target)
                {
                    ids.insert(id.clone());
                }
            }
        }
        let items = ids
            .iter()
            .map(|id| {
                let (key, item) = self.items().get_key_value(id).unwrap();
                (key.as_str(), item)
            })
            .collect();
        Selection {
            revision: self.revision(),
            items,
            matches: None,
            note_checks: None,
            distance: None,
            truncated: None,
        }
    }

    pub fn find(
        &self,
        term: &str,
        source: Option<&str>,
        notes: bool,
        target: Option<&str>,
    ) -> Selection<'_> {
        let notes = notes || target.is_some();
        let text = term.to_lowercase();
        let hits: BTreeSet<_> = self
            .items()
            .iter()
            .filter(|(id, item)| {
                if notes && !matches!(&item.body, Annotation { target: t, .. } if target.is_none_or(|id| id == t)) {
                    return false;
                }
                source.is_none_or(|s| item.sources.iter().any(|a| a.matches(s)))
                    && (text.is_empty()
                        || id.to_lowercase().contains(&text)
                        || match &item.body {
                            Abstraction { name, description } => [name, description]
                                .iter()
                                .any(|s| s.to_lowercase().contains(&text)),
                            Annotation { content, origin, .. } => content.to_lowercase().contains(&text)
                                || (notes && origin.to_lowercase().contains(&text)),
                            Relation {
                                predicate,
                                description,
                                ..
                            } => [predicate.value(), description]
                                .iter()
                                .any(|s| s.to_lowercase().contains(&text)),
                            Placement { .. } => false,
                        })
            })
            .map(|(id, _)| id.clone())
            .collect();
        let mut out = self.result(hits.clone(), source.is_some() && !notes);
        out.matches = Some(hits);
        if notes {
            let sources = out.items.values().flat_map(|item| &item.sources);
            let mut evidence = inspect_sources(&self.workspace, sources, false).into_iter();
            out.note_checks = Some(
                out.items
                    .iter()
                    .map(|(&id, item)| {
                        let checks = evidence.by_ref().take(item.sources.len()).collect();
                        (id, checks)
                    })
                    .collect(),
            );
        }
        out
    }

    pub fn show(&self, id: &str) -> Result<Selection<'_>> {
        ensure!(self.items().contains_key(id), "unknown id {id}");
        let mut ids = BTreeSet::from([id.to_owned()]);
        for (other, item) in self.items() {
            if matches!(&item.body,Relation{from,to,..} if from==id || to==id)
                || matches!(&item.body,Placement{target,..} if target==id)
            {
                ids.insert(other.clone());
            }
        }
        Ok(self.result(ids, true))
    }

    pub fn expand<'a>(
        &'a self,
        start: &'a str,
        depth: usize,
        direction: Direction,
        relations: &[Predicate],
    ) -> Result<Selection<'a>> {
        ensure!(
            matches!(
                self.items().get(start).map(|i| &i.body),
                Some(Abstraction { .. })
            ),
            "expected abstraction id {start}"
        );
        for predicate in relations {
            predicate.validate()?;
        }
        let mut adj: HashMap<&str, Vec<(&str, &str)>> = HashMap::new();
        for (id, item) in self.items() {
            if let Relation {
                from,
                to,
                predicate,
                ..
            } = &item.body
            {
                if !relations.is_empty() && !relations.contains(predicate) {
                    continue;
                }
                if direction != Direction::Incoming {
                    adj.entry(from).or_default().push((id, to));
                }
                if direction != Direction::Outgoing {
                    adj.entry(to).or_default().push((id, from));
                }
            }
        }
        let mut queue = VecDeque::from([start]);
        let mut distances = BTreeMap::from([(start, 0usize)]);
        let mut ids = BTreeSet::from([start.to_string()]);
        let mut truncated = false;
        while let Some(here) = queue.pop_front() {
            let distance = distances[here];
            for &(edge, next) in adj.get(here).into_iter().flatten() {
                if distance == depth && !distances.contains_key(next) {
                    truncated = true;
                    continue;
                }
                ids.insert(edge.to_owned());
                if let std::collections::btree_map::Entry::Vacant(v) = distances.entry(next) {
                    v.insert(distance + 1);
                    queue.push_back(next);
                    ids.insert(next.to_owned());
                }
            }
        }
        let mut out = self.result(ids, true);
        out.distance = Some(distances);
        out.truncated = Some(truncated);
        Ok(out)
    }
}
