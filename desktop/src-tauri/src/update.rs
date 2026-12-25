//! Starts an update that the user has confirmed. The service downloaded it and compared its digest. It is
//! compared here once more, right before it runs, so nothing can take its place in between.

use std::{
    fmt::Write as _,
    fs::File,
    io::{BufReader, Read},
    path::Path,
};

use sha2::{Digest, Sha256};
use tauri::AppHandle;

pub fn install(app: &AppHandle, installer: &Path, expected: &str) -> Result<(), String> {
    if digest(installer)? != expected.to_ascii_lowercase() {
        return Err("The update changed after it was checked, so it was not started.".into());
    }
    start(installer)?;
    // The installer waits for NEXUS to end, replaces the program and starts it again.
    app.exit(0);
    Ok(())
}

#[cfg(windows)]
fn start(installer: &Path) -> Result<(), String> {
    std::process::Command::new(installer)
        .args(["/P", "/UPDATE", "/R"])
        .spawn()
        .map(|_| ())
        .map_err(|error| format!("The update could not be started: {error}"))
}

#[cfg(not(windows))]
fn start(_: &Path) -> Result<(), String> {
    Err("Updates are only installed on Windows.".into())
}

fn digest(file: &Path) -> Result<String, String> {
    let file = File::open(file).map_err(|error| format!("The update is not there: {error}"))?;
    let (mut input, mut hash, mut piece) = (BufReader::new(file), Sha256::new(), vec![0; 1 << 16]);
    loop {
        match input.read(&mut piece).map_err(|error| error.to_string())? {
            0 => break,
            size => hash.update(&piece[..size]),
        }
    }
    Ok(hash
        .finalize()
        .iter()
        .fold(String::new(), |mut text, byte| {
            let _ = write!(text, "{byte:02x}");
            text
        }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_digest_is_that_of_the_file() {
        let path = std::env::temp_dir().join(format!("nexus-digest-{}", std::process::id()));
        std::fs::write(&path, b"abc").expect("a file");
        let found = digest(&path);
        std::fs::remove_file(&path).expect("the file");
        assert_eq!(
            found.as_deref(),
            Ok("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        );
    }

    #[test]
    fn a_file_that_is_gone_is_reported() {
        assert!(digest(Path::new("/nowhere/NEXUS-Setup.exe")).is_err());
    }
}
