//! Windows source access shared by anchor checks and the browser.
use super::Workspace;
use std::{
    fs::{File, OpenOptions},
    io,
    os::windows::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
};
use winapi_util::file;
use windows_sys::Win32::Storage::FileSystem::{
    FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT,
    FILE_SHARE_READ,
};

fn denied() -> io::Error {
    io::Error::new(
        io::ErrorKind::PermissionDenied,
        "expected a regular project file outside graph storage",
    )
}

fn pin(path: &Path, directory: bool) -> io::Result<File> {
    // Don't follow the last component. Keep every parent open without write
    // or delete sharing until the final handle and its identity are checked.
    let file = OpenOptions::new()
        .read(true)
        .share_mode(FILE_SHARE_READ)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS)
        .open(path)?;
    let meta = file.metadata()?;
    if meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
        || meta.is_dir() != directory
        || !file::typ(&file)?.is_disk()
    {
        return Err(denied());
    }
    Ok(file)
}

impl Workspace {
    /// Open a single-link source for reading, excluding redirects and graph storage.
    pub fn open_source(&self, name: &str) -> io::Result<File> {
        let mut path = self.root().to_owned();
        let mut parents = vec![pin(&path, true)?];
        let mut parts = name.split(['/', '\\']).peekable();
        while let Some(part) = parts.next() {
            if part.is_empty()
                || part.contains(':')
                || part.ends_with([' ', '.'])
                || part.eq_ignore_ascii_case(".tekelili")
            {
                return Err(denied());
            }
            path.push(part);
            if parts.peek().is_some() {
                parents.push(pin(&path, true)?);
            }
        }
        let input = pin(&path, false)?;
        let info = file::information(&input)?;
        // Canonicalization also expands DOS short names, including aliases of
        // the private directory. Check the graph and lock by file identity.
        let resolved = path.canonicalize()?;
        let relative = resolved.strip_prefix(self.root()).map_err(|_| denied())?;
        if info.number_of_links() != 1
            || relative.iter().any(|p| p.eq_ignore_ascii_case(".tekelili"))
        {
            return Err(denied());
        }
        for store in [self.graph_path(), &self.lock_path()] {
            match File::open(store) {
                Ok(handle) => {
                    let other = file::information(&handle)?;
                    if other.volume_serial_number() == info.volume_serial_number()
                        && other.file_index() == info.file_index()
                    {
                        return Err(denied());
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::NotFound => (),
                Err(e) => return Err(e),
            }
        }
        Ok(input)
    }
}
