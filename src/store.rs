use crate::{
    Command,
    model::{Body, Graph, Item},
    source::Source,
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File, OpenOptions},
    io::{self, Write},
    path::{Path, PathBuf},
};
use tempfile::NamedTempFile;

#[derive(Serialize, Deserialize, Default)]
#[serde(deny_unknown_fields)]
pub struct Store {
    pub current: Graph,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    previous: Option<Graph>,
    #[serde(default)]
    author: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Batch {
    base_revision: u64,
    author: String,
    #[serde(default)]
    inputs: Vec<Source>,
    operations: Vec<Operation>,
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
enum Operation {
    Create { id: String, item: Item },
    Update { id: String, item: Item },
    Delete { id: String },
}

pub fn read(path: &Path) -> Result<Store> {
    let data: Store =
        serde_json::from_reader(io::BufReader::new(File::open(path).with_context(|| {
            format!(
                "open {} (use tkll init for a new workspace)",
                path.display()
            )
        })?))?;
    data.current.validate()?;
    Ok(data)
}

impl Store {
    pub fn history(&self) -> Value {
        let Some(before) = &self.previous else {
            return json!({"revision":self.current.revision,"previous":null});
        };
        let changed: BTreeSet<_> = before
            .items
            .keys()
            .chain(self.current.items.keys())
            .filter(|id| before.items.get(*id) != self.current.items.get(*id))
            .collect();
        let changes: Vec<_> = changed
            .iter()
            .map(|id| {
                json!({
                    "id":id,"before":before.items.get(*id),"after":self.current.items.get(*id)
                })
            })
            .collect();
        let mut references = Vec::new();
        for (id, item) in &self.current.items {
            let affected = match &item.body {
                Body::Relation { from, to, .. } => changed.contains(from) || changed.contains(to),
                Body::Annotation { target, .. } | Body::Placement { target, .. } => {
                    changed.contains(target)
                }
                Body::Abstraction { .. } => false,
            };
            if affected && !changed.contains(id) {
                references.push(id);
            }
        }
        json!({"revision":self.current.revision,"author":self.author,"previous":before.revision,
            "changes":changes,"unchangedReferences":references})
    }
}

fn edit(data: &Store, batch: Batch) -> Result<(Graph, Vec<Source>)> {
    let mut next = data.current.clone();
    // Older batches could declare the complete file once in inputs. This
    // binds their ranges to a real version without trusting today's file.
    let versions: BTreeMap<_, _> = batch
        .inputs
        .iter()
        .filter(|s| s.start.is_none())
        .map(|s| (s.path.clone(), s.sha256.clone()))
        .collect();
    let mut checks = batch.inputs;
    ensure!(!batch.operations.is_empty(), "empty batch");
    for operation in batch.operations {
        let (id, mut item, mut retained) = match operation {
            Operation::Create { id, item } => {
                ensure!(
                    !next.items.contains_key(&id) && !next.retired.contains(&id),
                    "duplicate or retired id {id}"
                );
                (id, item, Vec::new())
            }
            Operation::Update { id, item } => {
                let old = next
                    .items
                    .remove(&id)
                    .with_context(|| format!("unknown id {id}"))?;
                ensure!(
                    std::mem::discriminant(&old.body) == std::mem::discriminant(&item.body),
                    "{id}: cannot change type"
                );
                // Only a source-only edit may carry forward stale evidence.
                let retained = if old.body == item.body {
                    old.sources
                } else {
                    Vec::new()
                };
                (id, item, retained)
            }
            Operation::Delete { id } => {
                ensure!(next.items.remove(&id).is_some(), "unknown id {id}");
                ensure!(
                    data.current.items.contains_key(&id),
                    "{id}: cannot delete a newly created id in the same batch"
                );
                next.retired.insert(id);
                continue;
            }
        };
        for source in &mut item.sources {
            // Consume each old entry once. A duplicate is a new input.
            if let Some(i) = retained.iter().position(|s| s == source) {
                retained.swap_remove(i);
                continue;
            }
            if source.start.is_some() && source.file_sha256.is_none() {
                source.file_sha256 = versions.get(&source.path).cloned();
            }
            checks.push(source.clone());
        }
        next.items.insert(id, item);
    }
    // A no-op would discard the only undo snapshot.
    ensure!(next.items != data.current.items, "batch makes no changes");
    Ok((next, checks))
}

fn publish(path: &Path, data: &Store, inputs: &[Source], root: &Path) -> Result<()> {
    let mut tmp = NamedTempFile::new_in(path.parent().unwrap())?;
    {
        let mut writer = io::BufWriter::new(&mut tmp);
        serde_json::to_writer_pretty(&mut writer, data)?;
        writeln!(writer)?;
        writer.flush()?;
    }
    tmp.as_file().sync_all()?;
    for source in inputs {
        source.check(root, path)?;
    }
    if data.current.revision == 0 {
        // Initial creation must not replace a dangling symlink or a racing file.
        tmp.persist_noclobber(path)?;
    } else {
        tmp.persist(path)?;
    }
    Ok(())
}

pub fn lock_path(path: &Path) -> PathBuf {
    path.with_file_name(format!(
        ".{}.lock",
        path.file_name().unwrap().to_string_lossy()
    ))
}

pub fn write(root: &Path, path: &Path, cmd: Command) -> Result<Value> {
    // Parse before locking, so a slow pipe cannot block other writers.
    let (base, author, batch) = match cmd {
        Command::Apply { .. } => {
            let b: Batch = serde_json::from_reader(io::stdin().lock()).context("invalid batch")?;
            ensure!(!b.author.trim().is_empty(), "missing author");
            (b.base_revision, b.author.clone(), Some(b))
        }
        Command::Undo { base_revision } => (base_revision, "undo".into(), None),
        Command::Init => (0, String::new(), None),
        _ => unreachable!(),
    };
    let parent = path.parent().unwrap();
    if matches!(cmd, Command::Init) && !parent.as_os_str().is_empty() {
        fs::create_dir_all(parent)?;
    }
    ensure!(path.file_name().is_some(), "expected graph file path");
    // The graph itself is atomically replaced, so lock a stable sibling.
    let lock = OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(lock_path(path))?;
    lock.lock()?;
    if matches!(cmd, Command::Init) {
        ensure!(!path.try_exists()?, "graph already exists");
        publish(path, &Store::default(), &[], root)?;
        return Ok(json!({"revision":0,"graph":path}));
    }
    let data = read(path)?;
    ensure!(
        base == data.current.revision,
        "revision conflict: expected {base}, current {}",
        data.current.revision
    );
    let (mut current, inputs) = if let Some(batch) = batch {
        edit(&data, batch)?
    } else {
        let mut back = data.previous.context("no previous revision")?;
        back.retired.extend(
            data.current
                .items
                .keys()
                .chain(data.current.retired.iter())
                .filter(|id| !back.items.contains_key(*id))
                .cloned(),
        );
        (back, vec![])
    };
    current.revision = base.checked_add(1).context("revision overflow")?;
    current.validate()?;
    let data = Store {
        current,
        author,
        previous: Some(data.current),
    };
    let preview = matches!(cmd, Command::Apply { preview: true });
    if preview {
        for source in &inputs {
            source.check(root, path)?;
        }
        Ok(json!({"preview":data.history(),"revision":base}))
    } else {
        publish(path, &data, &inputs, root)?;
        Ok(json!({"revision":data.current.revision,"author":data.author}))
    }
}
