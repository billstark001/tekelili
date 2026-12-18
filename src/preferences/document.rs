//! Validate the entire JSON5 document, but edit only token ranges in the two
//! objects that own preferences. Trivia (especially comments) stays in place.
use super::{Error, Key, Preferences};
use json5::char::{is_json5_line_terminator, is_json5_whitespace};
use std::ops::Range;

type Span = Range<usize>;
const SYNTAX: Error = Error::Invalid("malformed JSON5");

// The serde parser decodes values and validates syntax but does not expose
// offsets. Index the original tokens, ignoring separators in strings/comments.
fn tokens(text: &str) -> Result<Vec<Span>, Error> {
    let mut chars = text.char_indices().peekable();
    let mut spans = Vec::new();
    let mut depth = 0usize;
    while let Some((start, c)) = chars.next() {
        match c {
            c if is_json5_whitespace(c) => continue,
            '/' => {
                match chars.next() {
                    Some((_, '/')) => {
                        chars.find(|(_, c)| is_json5_line_terminator(*c));
                    }
                    Some((_, '*')) => {
                        while let Some((_, c)) = chars.next() {
                            if c == '*' && chars.next_if(|(_, c)| *c == '/').is_some() {
                                break;
                            }
                        }
                    }
                    _ => return Err(SYNTAX),
                }
                continue;
            }
            '\'' | '"' => {
                while let Some((_, next)) = chars.next() {
                    if next == c {
                        break;
                    }
                    if next == '\\' {
                        chars.next();
                    }
                }
            }
            '[' | '{' => {
                depth += 1;
                if depth > 128 {
                    return Err(Error::Invalid("configuration nested too deeply"));
                }
            }
            ']' | '}' => depth = depth.checked_sub(1).ok_or(SYNTAX)?,
            ':' | ',' => (),
            _ => {
                while chars
                    .next_if(|(_, c)| !is_json5_whitespace(*c) && !"{}[]/,:".contains(*c))
                    .is_some()
                {}
            }
        }
        spans.push(start..chars.peek().map_or(text.len(), |(i, _)| *i));
    }
    json5::from_str::<serde::de::IgnoredAny>(text).map_err(|_| SYNTAX)?;
    Ok(spans)
}

struct Member {
    name: String,
    key: Span,
    colon: Span,
    value: Span,
    comma: Option<Span>,
}

struct Object {
    start: usize,
    members: Vec<Member>,
}

impl Object {
    fn parse(text: &str, spans: &[Span]) -> Result<Self, Error> {
        let open = spans.first().ok_or(SYNTAX)?;
        if &text[open.clone()] != "{" {
            return Err(Error::Invalid("expected an object for the root and ui"));
        }
        let mut members = Vec::new();
        let mut rest = &spans[1..spans.len() - 1];
        while let [key, colon, value, ..] = rest {
            let raw = &text[key.clone()];
            let name = if raw.starts_with(['\'', '"']) {
                json5::from_str(raw)
            } else {
                // Escaped Unicode is also valid in an unquoted identifier.
                json5::from_str(&format!("\"{raw}\""))
            }
            .map_err(|_| SYNTAX)?;
            let mut depth = 0;
            let mut end = 2;
            while let Some(span) = rest.get(end) {
                match &text[span.clone()] {
                    "{" | "[" => depth += 1,
                    "}" | "]" => depth -= 1,
                    "," if depth == 0 => break,
                    _ => (),
                }
                end += 1;
            }
            let comma = rest.get(end).cloned();
            members.push(Member {
                name,
                key: key.clone(),
                colon: colon.clone(),
                value: value.start..rest[end - 1].end,
                comma,
            });
            rest = rest.get(end + 1..).unwrap_or_default();
        }
        Ok(Self {
            start: open.end,
            members,
        })
    }

    fn get(&self, name: &str) -> Result<Option<&Member>, Error> {
        let mut found = self.members.iter().filter(|m| m.name == name);
        let first = found.next();
        if found.next().is_some() {
            return Err(Error::Invalid("duplicate preference key"));
        }
        Ok(first)
    }

    fn insert(&self, text: &str, field: &str) -> String {
        // Prepend, leaving any leading comment attached to its original key.
        let tail = &text[self.start..];
        let whitespace = &tail[..tail.len() - tail.trim_start_matches(is_json5_whitespace).len()];
        let indent = if self.members.is_empty() && whitespace.contains(['\r', '\n']) {
            "  "
        } else {
            ""
        };
        let comma = if self.members.is_empty() { "" } else { "," };
        let mut result = text.to_owned();
        result.insert_str(self.start, &format!("{whitespace}{indent}{field}{comma}"));
        result
    }

    fn remove(&self, text: &str, item: &Member) -> String {
        let mut result = text.to_owned();
        // Work right to left so every span still refers to the original file.
        // Remove indentation belonging to the member, but never an adjacent comment.
        let previous = self
            .members
            .iter()
            .rev()
            .filter_map(|m| m.comma.as_ref())
            .find(|comma| comma.end <= item.key.start);
        let start = previous.map_or(self.start, |comma| comma.end);
        let blank = |span: Span| text[span].chars().all(is_json5_whitespace);
        if let Some(comma) = &item.comma {
            result.replace_range(comma.clone(), "");
        }
        if blank(item.key.end..item.colon.start) && blank(item.colon.end..item.value.start) {
            result.replace_range(item.key.start..item.value.end, "");
        } else {
            for range in [&item.value, &item.colon, &item.key] {
                result.replace_range(range.clone(), "");
            }
        }
        if blank(start..item.key.start) {
            result.replace_range(start..item.key.start, "");
        }
        if item.comma.is_none()
            && let Some(comma) = previous
        {
            result.replace_range(comma.clone(), "");
        }
        result
    }
}

pub(super) struct Document {
    root: Object,
    ui: Option<Object>,
    pub prefs: Preferences,
}

impl Document {
    pub fn parse(text: &str) -> Result<Self, Error> {
        let spans = tokens(text)?;
        let root = Object::parse(text, &spans)?;
        let Some(member) = root.get("ui")? else {
            return Ok(Self {
                root,
                ui: None,
                prefs: Preferences::default(),
            });
        };
        let start = spans.partition_point(|span| span.start < member.value.start);
        let end = spans.partition_point(|span| span.end <= member.value.end);
        let ui = Object::parse(text, &spans[start..end])?;
        let read = |key: Key| -> Result<Option<String>, Error> {
            let Some(item) = ui.get(key.name())? else {
                return Ok(None);
            };
            let value: String = json5::from_str(&text[item.value.clone()])
                .map_err(|_| Error::Invalid("expected a preference string"))?;
            key.validate(&value)?;
            Ok(Some(value))
        };
        let prefs = Preferences {
            language: read(Key::Language)?,
            theme: read(Key::Theme)?,
        };
        Ok(Self {
            root,
            ui: Some(ui),
            prefs,
        })
    }

    pub fn edit(&self, text: &str, key: Key, value: Option<&str>) -> Result<String, Error> {
        let name = key.name();
        if let Some(ui) = &self.ui
            && let Some(item) = ui.get(name)?
        {
            let Some(value) = value else {
                return Ok(ui.remove(text, item));
            };
            // Both the old and new values are validated strings. Preserve the quotes.
            let mut result = text.to_owned();
            result.replace_range(item.value.start + 1..item.value.end - 1, value);
            return Ok(result);
        }
        let Some(value) = value else {
            return Ok(text.to_owned());
        };
        let field = format!("\"{name}\": \"{value}\"");
        Ok(match &self.ui {
            Some(ui) => ui.insert(text, &field),
            None => self.root.insert(text, &format!("\"ui\": {{ {field} }}")),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn set_theme(text: &str, value: Option<&str>) -> String {
        Document::parse(text)
            .unwrap()
            .edit(text, Key::Theme, value)
            .unwrap()
    }

    #[test]
    fn insert_then_reset_preserves_existing_ui_bytes() {
        for text in [
            "{ ui: {} }",
            "{ ui: {\r\n  /* retain me */\r\n} }",
            "{ ui: { // existing key\n  language: 'ja',\n} }",
            "{ui:{nested:[{theme:true},'/* } */'],other:NaN}}",
        ] {
            let inserted = set_theme(text, Some("dark"));
            assert_eq!(set_theme(&inserted, None), text);
        }
    }

    #[test]
    fn reset_last_key_preserves_neighbors_and_comments() {
        let text = "{ui:{key:1, // before\n  theme : 'light' /* after */}}";
        assert_eq!(
            set_theme(text, None),
            "{ui:{key:1 // before\n   /* after */}}"
        );
    }

    #[test]
    fn refuse_excessive_depth_before_recursing_into_unknown_values() {
        let text = format!("{{unknown:{}0{}}}", "[".repeat(5000), "]".repeat(5000));
        assert!(matches!(Document::parse(&text), Err(Error::Invalid(_))));
    }
}
