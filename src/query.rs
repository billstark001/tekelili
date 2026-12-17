use crate::model::{Body::*, Graph, Item};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet, HashMap, VecDeque};

impl Graph {
    fn title(&self, id: &str) -> String {
        if let Abstraction { name, .. } = &self.items[id].body {
            format!("{id} {name}")
        } else {
            id.to_owned()
        }
    }
    pub fn summary(&self, id: &str, item: &Item) -> String {
        let body = match &item.body {
            Abstraction { name, description } => format!("{name} {description}"),
            Annotation {
                target,
                content,
                origin,
                ..
            } => format!("@{target} {content} ({origin})"),
            Relation {
                from,
                predicate,
                to,
                description,
            } => format!(
                "{} -{predicate}-> {} {description}",
                self.title(from),
                self.title(to)
            ),
            Placement {
                target,
                level,
                center,
                size,
                primary,
            } => format!("@{target} L{level} {center:?} {size:?} primary={primary}"),
        };
        let refs = item
            .sources
            .iter()
            .map(|s| format!(" {}", s.location()))
            .collect::<String>();
        format!("[{id}] {}{refs}", body.trim_end())
    }
    pub fn result(&self, mut ids: BTreeSet<String>, context: bool) -> Value {
        // Return an edge's endpoints and the notes on all selected objects in one read.
        if context {
            // A note can point at an edge. Resolve it before collecting endpoints.
            let targets: Vec<_> = ids
                .iter()
                .filter_map(|id| match &self.items[id].body {
                    Placement { target, .. } | Annotation { target, .. } => Some(target.clone()),
                    _ => None,
                })
                .collect();
            ids.extend(targets);
            let mut endpoints = Vec::new();
            for id in &ids {
                if let Relation { from, to, .. } = &self.items[id].body {
                    endpoints.extend([from.clone(), to.clone()]);
                }
            }
            ids.extend(endpoints);
            for (id, item) in &self.items {
                if let Annotation { target, .. } = &item.body
                    && ids.contains(target)
                {
                    ids.insert(id.clone());
                }
            }
        }
        let items: BTreeMap<_, _> = ids.iter().map(|id| (id, &self.items[id])).collect();
        json!({"revision":self.revision,"items":items})
    }

    pub fn find(
        &self,
        term: &str,
        source: Option<&str>,
        notes: bool,
        target: Option<&str>,
    ) -> Value {
        let text = term.to_lowercase();
        let hits: BTreeSet<_> = self
            .items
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
                            } => [predicate, description]
                                .iter()
                                .any(|s| s.to_lowercase().contains(&text)),
                            Placement { .. } => false,
                        })
            })
            .map(|(id, _)| id.clone())
            .collect();
        let mut out = self.result(hits.clone(), source.is_some() && !notes);
        out["matches"] = json!(hits);
        out
    }

    pub fn show(&self, id: &str) -> Result<Value> {
        ensure!(self.items.contains_key(id), "unknown id {id}");
        let mut ids = BTreeSet::from([id.to_owned()]);
        for (other, item) in &self.items {
            if matches!(&item.body,Relation{from,to,..} if from==id || to==id)
                || matches!(&item.body,Placement{target,..} if target==id)
            {
                ids.insert(other.clone());
            }
        }
        Ok(self.result(ids, true))
    }

    pub fn expand(
        &self,
        start: &str,
        depth: usize,
        incoming: bool,
        outgoing: bool,
        relations: &[String],
    ) -> Result<Value> {
        ensure!(
            matches!(
                self.items.get(start).map(|i| &i.body),
                Some(Abstraction { .. })
            ),
            "expected abstraction id {start}"
        );
        let mut adj: HashMap<&str, Vec<(&str, &str)>> = HashMap::new();
        for (id, item) in &self.items {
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
                if !incoming {
                    adj.entry(from).or_default().push((id, to));
                }
                if !outgoing {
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
        out["distance"] = json!(distances);
        out["truncated"] = json!(truncated);
        Ok(out)
    }
}
