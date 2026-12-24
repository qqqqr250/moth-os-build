//! `mothctl dim on|off|toggle|status`: the Dim / Low-Power mode flag.
//!
//! Dim mode is a per-user low-glare preset shared with the deshell panel and
//! launcher command palette (`>dim`). The flag lives in
//! `$XDG_CONFIG_HOME/moth/dim` (falling back to `~/.config/moth/dim`), and
//! `MOTH_DIM_FILE` overrides the path. Nothing here needs root.

use std::env;
use std::fs;
use std::path::{Path, PathBuf};

pub const DIM_FILE: &str = "moth/dim";

fn non_empty_env(name: &str) -> Option<std::ffi::OsString> {
    env::var_os(name).filter(|v| !v.is_empty())
}

/// Path of the per-user dim-mode flag, honouring `MOTH_DIM_FILE` and
/// `XDG_CONFIG_HOME`.
pub fn dim_path() -> PathBuf {
    if let Some(p) = non_empty_env("MOTH_DIM_FILE") {
        return PathBuf::from(p);
    }
    let base = non_empty_env("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| non_empty_env("HOME").map(|h| PathBuf::from(h).join(".config")))
        .unwrap_or_else(|| PathBuf::from("/tmp"));
    base.join(DIM_FILE)
}

/// Interpret the flag file's text. Anything other than an explicit on value
/// (missing file, empty, garbage) means normal mode.
pub fn parse_dim_text(text: &str) -> bool {
    matches!(
        text.trim().to_ascii_lowercase().as_str(),
        "on" | "1" | "true" | "yes"
    )
}

pub fn read_dim_at(path: &Path) -> bool {
    fs::read_to_string(path)
        .map(|t| parse_dim_text(&t))
        .unwrap_or(false)
}

/// Atomically write the flag file (creating its directory when needed).
pub fn write_dim_at(path: &Path, on: bool) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| {
                format!("could not create {}: {}", parent.display(), e)
            })?;
        }
    }
    let name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("dim");
    let tmp = path.with_file_name(format!(".{}.tmp-{}", name, std::process::id()));
    fs::write(&tmp, if on { "on\n" } else { "off\n" })
        .map_err(|e| format!("could not write {}: {}", tmp.display(), e))?;
    fs::rename(&tmp, path).map_err(|e| {
        let _ = fs::remove_file(&tmp);
        format!("could not replace {}: {}", path.display(), e)
    })
}

/// Apply `on`, `off`, `toggle` or `status` to the flag at `path`. Returns the
/// resulting state; `status` never writes.
pub fn run_at(path: &Path, action: &str) -> Result<bool, String> {
    let current = read_dim_at(path);
    match action {
        "on" => {
            write_dim_at(path, true)?;
            Ok(true)
        }
        "off" => {
            write_dim_at(path, false)?;
            Ok(false)
        }
        "toggle" => {
            let next = !current;
            write_dim_at(path, next)?;
            Ok(next)
        }
        "status" | "show" => Ok(current),
        other => Err(format!(
            "unknown dim action '{}' (use on, off, toggle or status)",
            other
        )),
    }
}

pub fn status_line(on: bool, action: &str) -> String {
    if action == "status" || action == "show" {
        format!("Dim mode: {}", if on { "on" } else { "off" })
    } else if on {
        "Dim mode: on (low-glare palette, slower background updates).".to_string()
    } else {
        "Dim mode: off (full palette and refresh).".to_string()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temp_path(tag: &str) -> PathBuf {
        let n = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        std::env::temp_dir().join(format!("moth-dim-{}-{}", tag, n)).join("dim")
    }

    #[test]
    fn parses_flag_text() {
        assert!(parse_dim_text("on\n"));
        assert!(parse_dim_text(" ON "));
        assert!(parse_dim_text("1"));
        assert!(parse_dim_text("true"));
        assert!(!parse_dim_text("off\n"));
        assert!(!parse_dim_text(""));
        assert!(!parse_dim_text("banana"));
    }

    #[test]
    fn missing_file_is_off() {
        let path = temp_path("missing");
        assert!(!read_dim_at(&path));
        assert_eq!(run_at(&path, "status").unwrap(), false);
        assert!(!path.exists());
    }

    #[test]
    fn on_off_toggle_round_trip() {
        let path = temp_path("toggle");
        assert_eq!(run_at(&path, "on").unwrap(), true);
        assert!(read_dim_at(&path));
        assert_eq!(run_at(&path, "status").unwrap(), true);
        assert_eq!(run_at(&path, "toggle").unwrap(), false);
        assert!(!read_dim_at(&path));
        assert_eq!(run_at(&path, "toggle").unwrap(), true);
        assert_eq!(run_at(&path, "off").unwrap(), false);
        assert!(!read_dim_at(&path));
        assert!(run_at(&path, "sideways").is_err());
        let _ = fs::remove_dir_all(path.parent().unwrap());
    }

    #[test]
    fn status_line_is_descriptive() {
        assert!(status_line(true, "on").contains("low-glare"));
        assert!(status_line(false, "off").contains("full palette"));
        assert_eq!(status_line(true, "status"), "Dim mode: on");
        assert_eq!(status_line(false, "status"), "Dim mode: off");
    }
}
