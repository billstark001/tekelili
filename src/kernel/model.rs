use super::{Source, error::Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap, VecDeque};

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Item {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub sources: Vec<Source>,
    #[serde(flatten)]
    pub body: Body,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(tag = "type", rename_all = "lowercase", deny_unknown_fields)]
pub enum Body {
    Abstraction {
        name: String,
        #[serde(default)]
        description: String,
    },
    Relation {
        from: String,
        predicate: String,
        to: String,
        #[serde(default)]
        description: String,
    },
    Annotation {
        target: String,
        content: String,
        origin: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        rule: Option<String>,
    },
    Placement {
        target: String,
        level: u32,
        center: [f64; 2],
        size: [f64; 2],
        #[serde(default)]
        primary: bool,
    },
}

#[derive(Clone, Default, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Graph {
    pub revision: u64,
    #[serde(deserialize_with = "unique_items")]
    pub items: BTreeMap<String, Item>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub retired: BTreeSet<String>,
}

// A manual JSON merge may produce duplicate keys. Never silently keep the last one.
fn unique_items<'de, D: serde::Deserializer<'de>>(
    d: D,
) -> std::result::Result<BTreeMap<String, Item>, D::Error> {
    struct Items;
    impl<'de> serde::de::Visitor<'de> for Items {
        type Value = BTreeMap<String, Item>;
        fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str("items keyed by unique ID")
        }
        fn visit_map<M: serde::de::MapAccess<'de>>(
            self,
            mut map: M,
        ) -> std::result::Result<Self::Value, M::Error> {
            let mut items = BTreeMap::new();
            while let Some(id) = map.next_key::<String>()? {
                if items.contains_key(&id) {
                    return Err(serde::de::Error::custom(format!("duplicate id {id}")));
                }
                items.insert(id, map.next_value()?);
            }
            Ok(items)
        }
    }
    d.deserialize_map(Items)
}

impl Graph {
    pub fn validate(&self) -> Result<()> {
        use Body::*;
        let node = |id: &str| {
            matches!(
                self.items.get(id).map(|i| &i.body),
                Some(Abstraction { .. })
            )
        };
        let mut primary: HashMap<&str, usize> = HashMap::new();
        let mut children: HashMap<&str, Vec<&str>> = HashMap::new();
        let mut incoming: HashMap<&str, usize> = HashMap::new();
        for (id, item) in &self.items {
            ensure!(
                !id.is_empty() && !id.contains(char::is_whitespace) && !self.retired.contains(id),
                "invalid or retired id {id}"
            );
            for source in &item.sources {
                source.validate()?;
                ensure!(
                    source.sha256.len() == 64
                        && source.sha256.bytes().all(|b| b.is_ascii_hexdigit()),
                    "{id}: invalid sha256"
                );
            }
            match &item.body {
                Abstraction { name, .. } => ensure!(!name.trim().is_empty(), "{id}: missing name"),
                Relation {
                    from,
                    predicate,
                    to,
                    ..
                } => {
                    ensure!(
                        node(from) && node(to),
                        "{id}: unknown endpoint {from} or {to}"
                    );
                    ensure!(
                        !predicate.is_empty() && predicate.trim() == predicate,
                        "{id}: invalid predicate"
                    );
                    if predicate == "包含" {
                        children.entry(from).or_default().push(to);
                        incoming.entry(from).or_default();
                        *incoming.entry(to).or_default() += 1;
                    }
                }
                Annotation {
                    target,
                    content,
                    origin,
                    rule,
                } => {
                    ensure!(
                        matches!(
                            self.items.get(target).map(|i| &i.body),
                            Some(Abstraction { .. } | Relation { .. })
                        ),
                        "{id}: unknown annotation target {target}"
                    );
                    ensure!(
                        !content.trim().is_empty()
                            && !origin.trim().is_empty()
                            && rule.as_ref().is_none_or(|r| !r.trim().is_empty()),
                        "{id}: require content and origin"
                    );
                }
                Placement {
                    target,
                    center,
                    size,
                    primary: is_primary,
                    ..
                } => {
                    ensure!(
                        node(target)
                            && center.iter().all(|c| c.is_finite())
                            && size.iter().all(|s| s.is_finite() && *s > 0.),
                        "{id}: invalid placement"
                    );
                    *primary.entry(target).or_default() += usize::from(*is_primary);
                }
            }
        }
        for (id, n) in primary {
            ensure!(n == 1, "{id}: exactly one primary placement required");
        }
        // Only containment must be acyclic. Ordinary dependencies may be recursive.
        let mut roots: VecDeque<_> = incoming
            .iter()
            .filter(|(_, n)| **n == 0)
            .map(|(&id, _)| id)
            .collect();
        let mut left = incoming.len();
        while let Some(id) = roots.pop_front() {
            left -= 1;
            for &child in children.get(id).into_iter().flatten() {
                let count = incoming.get_mut(child).unwrap();
                *count -= 1;
                if *count == 0 {
                    roots.push_back(child);
                }
            }
        }
        ensure!(left == 0, "cycle in 包含");
        Ok(())
    }
}
