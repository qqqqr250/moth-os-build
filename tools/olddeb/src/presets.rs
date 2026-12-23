//! Data-driven presets under `/usr/share/olddeb/presets/*.conf`.
//!
//! Each preset is a plain `KEY=value` file:
//!
//! ```text
//! name=rescue
//! title=Rescue and maintenance toolkit
//! description=Disk health, recovery and hardware testing tools.
//! packages=smartmontools testdisk memtester ...
//! services=                    # systemd units enabled after installation
//! firewall=                    # named services opened in olddeb-firewall
//! ```
//!
//! `olddeb preset list|info|apply <name>` reads these files directly, so
//! adding a preset is a packaging change with no code changes.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use crate::fw;
use crate::util::{find_program, run_passthrough};

pub const PRESET_DIR: &str = "/usr/share/olddeb/presets";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Preset {
    pub name: String,
    pub title: String,
    pub description: String,
    pub packages: Vec<String>,
    pub services: Vec<String>,
    pub firewall: Vec<String>,
}

fn split_words(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    for word in text.split_whitespace() {
        // Allow comma-separated lists as a convenience.
        for part in word.split(',') {
            let part = part.trim();
            if !part.is_empty() && !out.iter().any(|w| w == part) {
                out.push(part.to_string());
            }
        }
    }
    out
}

/// Parse a preset file body. Returns an error only when required fields are
/// missing or malformed; unknown keys are ignored so newer presets load on
/// older tools.
pub fn parse_preset(text: &str) -> Result<Preset, String> {
    let mut fields: BTreeMap<String, String> = BTreeMap::new();
    for raw in text.lines() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            return Err(format!("expected KEY=value, got '{}'", line));
        };
        let key = key.trim().to_ascii_lowercase();
        let value = value.trim();
        fields.insert(key, value.to_string());
    }
    let name = fields
        .get("name")
        .cloned()
        .filter(|n| !n.is_empty())
        .ok_or_else(|| "preset has no name=".to_string())?;
    let title = fields
        .get("title")
        .cloned()
        .filter(|t| !t.is_empty())
        .unwrap_or_else(|| name.clone());
    let description = fields.get("description").cloned().unwrap_or_default();
    let packages = fields
        .get("packages")
        .map(|t| split_words(t))
        .unwrap_or_default();
    let services = fields
        .get("services")
        .map(|t| split_words(t))
        .unwrap_or_default();
    let firewall = fields
        .get("firewall")
        .map(|t| split_words(t))
        .unwrap_or_default();
    for service in &firewall {
        if fw::resolve_target(service).is_err() {
            return Err(format!(
                "preset '{}' names unknown firewall service '{}'",
                name, service
            ));
        }
    }
    Ok(Preset {
        name,
        title,
        description,
        packages,
        services,
        firewall,
    })
}

fn load_one(path: &Path) -> Result<Preset, String> {
    let text = fs::read_to_string(path)
        .map_err(|e| format!("could not read {}: {}", path.display(), e))?;
    let mut preset = parse_preset(&text).map_err(|e| format!("{}: {}", path.display(), e))?;
    if preset.name.is_empty() {
        preset.name = path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("preset")
            .to_string();
    }
    Ok(preset)
}

pub fn load_dir(dir: &Path) -> Result<Vec<Preset>, String> {
    let entries = fs::read_dir(dir)
        .map_err(|e| format!("could not read preset directory {}: {}", dir.display(), e))?;
    let mut files: Vec<PathBuf> = entries
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("conf"))
        .collect();
    files.sort();
    let mut presets = Vec::new();
    for file in files {
        match load_one(&file) {
            Ok(p) => presets.push(p),
            Err(e) => eprintln!("olddeb: skipping preset: {}", e),
        }
    }
    Ok(presets)
}

pub fn load_all() -> Result<Vec<Preset>, String> {
    let dir = std::env::var("OLDEB_PRESET_DIR").unwrap_or_else(|_| PRESET_DIR.to_string());
    load_dir(Path::new(&dir))
}

pub fn find<'a>(presets: &'a [Preset], name: &str) -> Option<&'a Preset> {
    let key = name.trim().to_ascii_lowercase();
    presets.iter().find(|p| p.name.to_ascii_lowercase() == key)
}

pub fn render_list(presets: &[Preset]) -> String {
    if presets.is_empty() {
        return "no presets installed (expected *.conf in /usr/share/olddeb/presets)".to_string();
    }
    let width = presets.iter().map(|p| p.name.len()).max().unwrap_or(4).max(4);
    let mut out = String::new();
    out.push_str("Available presets (apply with: sudo olddeb preset apply <name>)\n\n");
    for p in presets {
        out.push_str(&format!(
            "  {:<width$}  {} ({} packages{})\n",
            p.name,
            p.title,
            p.packages.len(),
            if p.firewall.is_empty() {
                String::new()
            } else {
                format!(", firewall: {}", p.firewall.join(" "))
            },
            width = width
        ));
        if !p.description.is_empty() {
            out.push_str(&format!("  {:<width$}  {}\n", "", p.description, width = width));
        }
        out.push('\n');
    }
    out
}

pub fn render_info(p: &Preset) -> String {
    let mut out = String::new();
    out.push_str(&format!("{} - {}\n", p.name, p.title));
    if !p.description.is_empty() {
        out.push_str(&format!("\n{}\n", p.description));
    }
    out.push_str(&format!(
        "\nPackages ({}): {}\n",
        p.packages.len(),
        if p.packages.is_empty() {
            "none".to_string()
        } else {
            p.packages.join(" ")
        }
    ));
    out.push_str(&format!(
        "Services to enable ({}): {}\n",
        p.services.len(),
        if p.services.is_empty() {
            "none".to_string()
        } else {
            p.services.join(" ")
        }
    ));
    out.push_str(&format!(
        "Firewall services to allow ({}): {}\n",
        p.firewall.len(),
        if p.firewall.is_empty() {
            "none (default-deny inbound stays in place)".to_string()
        } else {
            p.firewall.join(" ")
        }
    ));
    out
}

/// Print what applying the preset would do without touching the system.
/// Returns a list of suggested follow-up commands.
pub fn describe_plan(p: &Preset) -> String {
    let mut out = String::new();
    out.push_str(&format!("Preset '{}': {}\n", p.name, p.title));
    if !p.packages.is_empty() {
        out.push_str(&format!("  apt-get install: {}\n", p.packages.join(" ")));
    }
    for s in &p.services {
        out.push_str(&format!("  systemctl enable --now {}\n", s));
    }
    for f in &p.firewall {
        out.push_str(&format!("  olddeb firewall allow {}\n", f));
    }
    if p.packages.is_empty() && p.services.is_empty() && p.firewall.is_empty() {
        out.push_str("  (this preset installs nothing)\n");
    }
    out
}

/// Apply a preset: install packages with apt-get, enable services, allow
/// firewall services. Honours `dry_run` by only printing the plan.
pub fn apply_preset(p: &Preset, dry_run: bool) -> Result<(), String> {
    if dry_run {
        print!("{}", describe_plan(p));
        return Ok(());
    }
    if !p.packages.is_empty() {
        let apt = find_program("apt-get", &["/usr/bin", "/bin"])
            .or_else(|| find_program("apt", &["/usr/bin", "/bin"]))
            .ok_or_else(|| "apt-get not found".to_string())?;
        let mut args: Vec<&str> = vec!["install", "-y", "--no-install-recommends"];
        let pkg_refs: Vec<&str> = p.packages.iter().map(|s| s.as_str()).collect();
        args.extend(pkg_refs);
        println!("Installing packages: {}", p.packages.join(" "));
        run_passthrough(&apt.to_string_lossy(), &args)?;
    }
    if !p.services.is_empty() {
        let systemctl = find_program("systemctl", &["/usr/bin", "/bin"])
            .unwrap_or_else(|| PathBuf::from("systemctl"));
        for service in &p.services {
            println!("Enabling service: {}", service);
            run_passthrough(
                &systemctl.to_string_lossy(),
                &["enable", "--now", service.as_str()],
            )?;
        }
    }
    if !p.firewall.is_empty() {
        for service in &p.firewall {
            println!("Allowing firewall service: {}", service);
            let rules = fw::resolve_target(service)?;
            fw::add_persistent_at(Path::new(fw::PERSIST_PATH), &rules)?;
        }
        fw::apply_default().map_err(|e| format!("could not reload firewall: {}", e))?;
    }
    println!(
        "\nPreset '{}' applied. Packages already present were left untouched.",
        p.name
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    const RESCUE: &str = "\
# Rescue preset
name=rescue
title=Rescue and maintenance toolkit
description=Disk health and recovery tools.
packages=smartmontools testdisk memtester, gddrescue
services=
firewall=
";

    #[test]
    fn parse_required_and_lists() {
        let p = parse_preset(RESCUE).unwrap();
        assert_eq!(p.name, "rescue");
        assert_eq!(p.title, "Rescue and maintenance toolkit");
        assert_eq!(p.description, "Disk health and recovery tools.");
        assert_eq!(
            p.packages,
            vec!["smartmontools", "testdisk", "memtester", "gddrescue"]
        );
        assert!(p.services.is_empty());
        assert!(p.firewall.is_empty());
        assert!(parse_preset("title=x\npackages=a\n").is_err());
        assert!(parse_preset("name=x\nnot a pair\n").is_err());
        let defaults = parse_preset("name=bare\n").unwrap();
        assert_eq!(defaults.title, "bare");
    }

    #[test]
    fn firewall_names_validated() {
        let ok = parse_preset("name=lan\nfirewall=ssh samba cups\n").unwrap();
        assert_eq!(ok.firewall, vec!["ssh", "samba", "cups"]);
        assert!(parse_preset("name=bad\nfirewall=nonsense\n").is_err());
    }

    #[test]
    fn load_dir_reads_sorted_confs() {
        let n = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let dir = std::env::temp_dir().join(format!("olddeb-presets-{}", n));
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join("b.conf"), "name=b\ntitle=Second\npackages=tmux\n").unwrap();
        fs::write(dir.join("a.conf"), RESCUE).unwrap();
        fs::write(dir.join("ignored.txt"), "not a preset").unwrap();
        let list = load_dir(&dir).unwrap();
        assert_eq!(list.len(), 2);
        assert_eq!(find(&list, "RESCUE").unwrap().name, "rescue");
        assert_eq!(list[0].name, "rescue");
        assert_eq!(list[1].name, "b");
        let text = render_list(&list);
        assert!(text.contains("rescue"));
        assert!(text.contains("Second"));
        let info = render_info(&list[1]);
        assert!(info.contains("Packages (1):"));
        assert!(info.contains("default-deny"));
        let plan = describe_plan(&list[1]);
        assert!(plan.contains("apt-get install: tmux"));
        let _ = fs::remove_dir_all(&dir);
    }
}
