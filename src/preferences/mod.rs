//! User preferences belong to the local application, never to a graph or its history.
mod document;

use document::Document;
use serde::{Deserialize, Serialize};
use std::{
    env, fs, io,
    io::Write,
    path::{Path, PathBuf},
};
use tempfile::NamedTempFile;

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("This preference was changed by another writer")]
    Conflict,
    #[error("Invalid preferences: {0}")]
    Invalid(&'static str),
    #[error("Cannot access preferences: {0}")]
    Unavailable(#[from] io::Error),
}

#[derive(Debug, Default, PartialEq, Serialize)]
pub struct Preferences {
    language: Option<String>,
    theme: Option<String>,
}

#[derive(Clone, Copy, Deserialize)]
enum Key {
    #[serde(rename = "ui.language")]
    Language,
    #[serde(rename = "ui.theme")]
    Theme,
}

impl Key {
    fn name(self) -> &'static str {
        match self {
            Self::Language => "language",
            Self::Theme => "theme",
        }
    }

    fn validate(self, value: &str) -> Result<(), Error> {
        match (self, value) {
            (Self::Language, "auto" | "en" | "zh-CN" | "ja")
            | (Self::Theme, "system" | "light" | "dark") => Ok(()),
            (Self::Language, _) => Err(Error::Invalid("unsupported ui.language")),
            (Self::Theme, _) => Err(Error::Invalid("unsupported ui.theme")),
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Change {
    key: Key,
    // Both fields are mandatory. Null means absent, including a request to reset.
    #[serde(deserialize_with = "Option::deserialize")]
    expected: Option<String>,
    #[serde(deserialize_with = "Option::deserialize")]
    value: Option<String>,
}

fn config_path() -> io::Result<PathBuf> {
    #[cfg(not(target_os = "macos"))]
    if let Some(dir) = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
    {
        return Ok(dir.join("tekelili/config.json5"));
    }
    #[cfg(windows)]
    if let Some(dir) = env::var_os("APPDATA")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
    {
        return Ok(dir.join("Tekelili/config.json5"));
    }
    let home = env::home_dir()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| io::Error::other("Home directory unavailable"))?;
    #[cfg(target_os = "macos")]
    let dir = home.join("Library/Application Support/Tekelili");
    #[cfg(not(target_os = "macos"))]
    let dir = home.join(".config/tekelili");
    Ok(dir.join("config.json5"))
}

pub fn access(change: Option<Change>) -> Result<Preferences, Error> {
    let path = config_path()?;
    match change {
        None => Ok(Document::parse(&read(&path, false)?)?.prefs),
        Some(change) => save(&path, change),
    }
}

fn read(path: &Path, writing: bool) -> io::Result<String> {
    let info = match path.symlink_metadata() {
        Ok(info) => info,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok("{\n}\n".into()),
        Err(e) => return Err(e),
    };
    if !info.is_file() {
        return Err(io::Error::other("Expected a regular configuration file"));
    }
    if writing && info.permissions().readonly() {
        return Err(io::Error::other("Read-only configuration file"));
    }
    fs::read_to_string(path)
}

fn save(path: &Path, change: Change) -> Result<Preferences, Error> {
    let Change {
        key,
        value,
        expected,
    } = change;
    for item in expected.iter().chain(&value) {
        key.validate(item)?;
    }
    let directory = path.parent().expect("configuration directory");
    fs::create_dir_all(directory)?;
    // The lock file remains stable when a different server replaces config.json5.
    let lock = fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(directory.join(".config.json5.lock"))?;
    lock.lock()?;
    let original = read(path, true)?;
    let doc = Document::parse(&original)?;
    let current = match key {
        Key::Language => &doc.prefs.language,
        Key::Theme => &doc.prefs.theme,
    };
    if current != &expected {
        return Err(Error::Conflict);
    }
    if current == &value {
        return Ok(doc.prefs);
    }
    let edited = doc.edit(&original, key, value.as_deref())?;
    let prefs = Document::parse(&edited)?.prefs;
    let mut tmp = NamedTempFile::new_in(directory)?;
    tmp.write_all(edited.as_bytes())?;
    tmp.as_file().sync_all()?;
    tmp.persist(path).map_err(|e| e.error)?;
    Ok(prefs)
}
