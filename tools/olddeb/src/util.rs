//! Small helpers shared by the `olddeb` control-center subcommands.
//!
//! No external crates: the tool is linked statically against musl for both
//! i386 and amd64 and must not pull in a runtime dependency.

use std::env;
use std::io;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

pub const OLDEB_VERSION: &str = match option_env!("OLDEB_VERSION") {
    Some(v) => v,
    None => "12.5.0",
};

#[cfg(unix)]
pub fn is_root() -> bool {
    extern "C" {
        fn geteuid() -> u32;
    }
    unsafe { geteuid() == 0 }
}

#[cfg(not(unix))]
pub fn is_root() -> bool {
    false
}

#[cfg(unix)]
pub fn is_tty(fd: i32) -> bool {
    extern "C" {
        fn isatty(fd: i32) -> i32;
    }
    unsafe { isatty(fd) != 0 }
}

#[cfg(not(unix))]
pub fn is_tty(_fd: i32) -> bool {
    false
}

pub fn find_in_path(prog: &str) -> Option<PathBuf> {
    if prog.contains('/') {
        let p = PathBuf::from(prog);
        return if p.is_file() { Some(p) } else { None };
    }
    let path = env::var_os("PATH")?;
    for dir in env::split_paths(&path) {
        let candidate = dir.join(prog);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    None
}

/// Find an executable that may live in sbin directories which are not always
/// in a non-root user's PATH.
pub fn find_program(prog: &str, extra_dirs: &[&str]) -> Option<PathBuf> {
    for dir in extra_dirs {
        let candidate = Path::new(dir).join(prog);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    find_in_path(prog)
}

pub fn run_output(prog: &str, args: &[&str]) -> io::Result<Output> {
    Command::new(prog).args(args).output()
}

/// Run a command attached to our stdio. Returns a readable error on failure.
pub fn run_passthrough(prog: &str, args: &[&str]) -> Result<(), String> {
    let status = Command::new(prog)
        .args(args)
        .status()
        .map_err(|e| format!("could not run {}: {}", prog, e))?;
    if status.success() {
        Ok(())
    } else {
        Err(format!(
            "{} {} failed (exit status {})",
            prog,
            args.join(" "),
            status.code().unwrap_or(-1)
        ))
    }
}

pub fn run_capture(prog: &str, args: &[&str]) -> Result<String, String> {
    let out = Command::new(prog)
        .args(args)
        .output()
        .map_err(|e| format!("could not run {}: {}", prog, e))?;
    let stdout = String::from_utf8_lossy(&out.stdout).to_string();
    let stderr = String::from_utf8_lossy(&out.stderr).to_string();
    if out.status.success() {
        Ok(stdout)
    } else {
        Err(format!(
            "{} {} failed: {}",
            prog,
            args.join(" "),
            stderr.trim()
        ))
    }
}

/// Format a byte count compactly for a 1024px-wide panel or a terminal table.
pub fn human_bytes(bytes: u64) -> String {
    const KIB: u64 = 1024;
    const MIB: u64 = 1024 * KIB;
    const GIB: u64 = 1024 * MIB;
    if bytes >= 100 * GIB {
        format!("{:.0} GB", bytes as f64 / GIB as f64)
    } else if bytes >= GIB {
        format!("{:.1} GB", bytes as f64 / GIB as f64)
    } else if bytes >= MIB {
        format!("{:.0} MB", bytes as f64 / MIB as f64)
    } else if bytes >= KIB {
        format!("{:.0} KB", bytes as f64 / KIB as f64)
    } else {
        format!("{} B", bytes)
    }
}

pub fn human_kb(kb: u64) -> String {
    human_bytes(kb.saturating_mul(1024))
}

/// Parse durations such as `30m`, `2h`, `90s`, `1h30m` or a bare number of
/// seconds. Returns seconds; zero is rejected.
pub fn parse_duration(text: &str) -> Result<u64, String> {
    let s = text.trim();
    if s.is_empty() {
        return Err("empty duration".to_string());
    }
    if let Ok(n) = s.parse::<u64>() {
        if n == 0 {
            return Err("duration must be greater than zero".to_string());
        }
        return Ok(n);
    }
    let mut total: u64 = 0;
    let mut number: u64 = 0;
    let mut digits = false;
    for ch in s.chars() {
        if let Some(d) = ch.to_digit(10) {
            number = number
                .checked_mul(10)
                .and_then(|v| v.checked_add(d as u64))
                .ok_or_else(|| format!("duration is too large: {}", text))?;
            digits = true;
            continue;
        }
        if !digits {
            return Err(format!(
                "invalid duration '{}' (examples: 30m, 2h, 90s)",
                text
            ));
        }
        let mult: u64 = match ch {
            's' | 'S' => 1,
            'm' | 'M' => 60,
            'h' | 'H' => 3600,
            'd' | 'D' => 86400,
            _ => {
                return Err(format!(
                    "invalid duration '{}' (examples: 30m, 2h, 90s)",
                    text
                ))
            }
        };
        total = total
            .checked_add(number.saturating_mul(mult))
            .ok_or_else(|| format!("duration is too large: {}", text))?;
        number = 0;
        digits = false;
    }
    if digits {
        total = total
            .checked_add(number)
            .ok_or_else(|| format!("duration is too large: {}", text))?;
    }
    if total == 0 {
        return Err("duration must be greater than zero".to_string());
    }
    Ok(total)
}

/// Format seconds as a short `1h 02m` / `30m` / `45s` string.
pub fn fmt_duration(secs: u64) -> String {
    if secs >= 3600 {
        let h = secs / 3600;
        let m = (secs % 3600) / 60;
        format!("{}h {:02}m", h, m)
    } else if secs >= 60 {
        format!("{}m", secs / 60)
    } else {
        format!("{}s", secs)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bytes_are_human_readable() {
        assert_eq!(human_bytes(512), "512 B");
        assert_eq!(human_bytes(5 * 1024), "5 KB");
        assert_eq!(human_bytes(412 * 1024 * 1024), "412 MB");
        assert_eq!(human_bytes(2 * 1024 * 1024 * 1024), "2.0 GB");
        assert_eq!(human_bytes(20 * 1024 * 1024 * 1024), "20.0 GB");
        assert_eq!(human_bytes(200 * 1024 * 1024 * 1024), "200 GB");
    }

    #[test]
    fn durations_parse() {
        assert_eq!(parse_duration("45s").unwrap(), 45);
        assert_eq!(parse_duration("30m").unwrap(), 1800);
        assert_eq!(parse_duration("2h").unwrap(), 7200);
        assert_eq!(parse_duration("1h30m").unwrap(), 5400);
        assert_eq!(parse_duration("90").unwrap(), 90);
        assert!(parse_duration("0").is_err());
        assert!(parse_duration("").is_err());
        assert!(parse_duration("10x").is_err());
        assert!(parse_duration("m").is_err());
        assert_eq!(fmt_duration(1800), "30m");
        assert_eq!(fmt_duration(3900), "1h 05m");
        assert_eq!(fmt_duration(42), "42s");
    }
}
