use super::{Error, error::Result};
use serde::{Deserialize, Deserializer, Serialize, Serializer};
use std::{fmt, str::FromStr};
use unicode_id_start::{is_id_continue, is_id_start};

#[derive(Debug, Copy, Clone, PartialEq, Eq, Hash)]
pub enum BuiltinPredicate {
    Contains,
}

impl BuiltinPredicate {
    const ALL: &[Self] = &[Self::Contains];

    pub fn key(self) -> &'static str {
        match self {
            Self::Contains => "tkll:contains",
        }
    }
}

/// Equality includes the kind. A free-text "tkll:contains" can never acquire
/// containment semantics, including after a round trip through storage.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum Predicate {
    Builtin(BuiltinPredicate),
    Text(String),
}

// ECMAScript IdentifierName characters, with Unicode 17.0 pinned in Cargo.toml.
// The input is already decoded JSON or a CLI argument. Do not unescape it again.
fn namespace(value: &str) -> Option<&str> {
    let (prefix, _) = value.split_once(':')?;
    let mut chars = prefix.chars();
    let first = chars.next()?;
    (matches!(first, '$' | '_') || is_id_start(first)).then_some(())?;
    chars
        .all(|c| matches!(c, '$' | '\u{200c}' | '\u{200d}') || is_id_continue(c))
        .then_some(prefix)
}

impl Predicate {
    /// The built-in key or decoded text, suitable for free-text search.
    pub fn value(&self) -> &str {
        match self {
            Self::Builtin(kind) => kind.key(),
            Self::Text(value) => value,
        }
    }

    pub(super) fn validate(&self) -> Result<()> {
        let text = self.value();
        ensure!(
            !text.is_empty() && text.trim() == text,
            "predicate cannot be empty or have surrounding whitespace"
        );
        Ok(())
    }
}

impl FromStr for Predicate {
    type Err = Error;

    fn from_str(raw: &str) -> Result<Self> {
        let predicate = match namespace(raw) {
            None => Self::Text(raw.to_owned()),
            Some("text") => Self::Text(raw["text:".len()..].to_owned()),
            Some("tkll") => {
                let kind = BuiltinPredicate::ALL
                    .iter()
                    .find(|kind| kind.key() == raw)
                    .ok_or_else(|| {
                        Error::Invalid(format!(
                            "unknown built-in predicate {raw:?}, use text:{raw} for free text"
                        ))
                    })?;
                Self::Builtin(*kind)
            }
            Some(prefix) => {
                return Err(Error::Invalid(format!(
                    "unknown predicate namespace {prefix:?}, use text:{raw} for free text"
                )));
            }
        };
        predicate.validate()?;
        Ok(predicate)
    }
}

/// Display the canonical wire spelling so an exact filter can be copied from CLI output.
impl fmt::Display for Predicate {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if let Self::Text(value) = self
            && namespace(value).is_some()
        {
            f.write_str("text:")?;
        }
        f.write_str(self.value())
    }
}

impl Serialize for Predicate {
    fn serialize<S: Serializer>(&self, serializer: S) -> std::result::Result<S::Ok, S::Error> {
        self.validate().map_err(serde::ser::Error::custom)?;
        serializer.collect_str(self)
    }
}

impl<'de> Deserialize<'de> for Predicate {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> std::result::Result<Self, D::Error> {
        String::deserialize(deserializer)?
            .parse()
            .map_err(serde::de::Error::custom)
    }
}
