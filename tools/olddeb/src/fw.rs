//! Firewall state: named services, persistent/temporary allow rules and
//! loading them on top of `/etc/olddeb/firewall.nft` through nftables.
//!
//! The base ruleset in `/etc/olddeb/firewall.nft` is never rewritten. Allowed
//! ports live in `/etc/olddeb/firewall.allowed` (permanent) and
//! `/run/olddeb-firewall.temp` (temporary, with an expiry timestamp). The
//! systemd unit runs `olddeb firewall apply`, which loads the base file and
//! appends one accept rule per allowed port in a single nft transaction.

use std::fmt;
use std::fs;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::util::{find_program, run_output};

pub const PERSIST_PATH: &str = "/etc/olddeb/firewall.allowed";
pub const TEMP_PATH: &str = "/run/olddeb-firewall.temp";
pub const BASE_PATH: &str = "/etc/olddeb/firewall.nft";

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Proto {
    Tcp,
    Udp,
}

impl Proto {
    pub fn as_str(self) -> &'static str {
        match self {
            Proto::Tcp => "tcp",
            Proto::Udp => "udp",
        }
    }

    pub fn parse(text: &str) -> Option<Proto> {
        match text.to_ascii_lowercase().as_str() {
            "tcp" => Some(Proto::Tcp),
            "udp" => Some(Proto::Udp),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Rule {
    pub proto: Proto,
    pub port: u16,
}

impl fmt::Display for Rule {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}/{}", self.proto.as_str(), self.port)
    }
}

const fn tcp(port: u16) -> Rule {
    Rule { proto: Proto::Tcp, port }
}

const fn udp(port: u16) -> Rule {
    Rule { proto: Proto::Udp, port }
}

/// Named services offered by `olddeb firewall allow <name>`.
pub const SERVICES: &[(&str, &[Rule])] = &[
    ("ssh", &[tcp(22)]),
    ("http", &[tcp(80)]),
    ("https", &[tcp(443)]),
    ("dns", &[udp(53), tcp(53)]),
    ("mdns", &[udp(5353)]),
    ("samba", &[tcp(445), tcp(139), udp(137), udp(138)]),
    ("cups", &[tcp(631)]),
    ("rsync", &[tcp(873)]),
    ("vnc", &[tcp(5900)]),
    ("rdp", &[tcp(3389)]),
];

/// Services shown as toggles in the control-center TUI.
pub const TUI_SERVICES: &[&str] = &[
    "ssh", "http", "https", "mdns", "samba", "cups", "rsync", "vnc",
];

pub fn service_names() -> Vec<&'static str> {
    SERVICES.iter().map(|(name, _)| *name).collect()
}

pub fn resolve_target(spec: &str) -> Result<Vec<Rule>, String> {
    let key = spec.trim().to_ascii_lowercase();
    if key.is_empty() {
        return Err("missing service or port (for example: ssh, 22 or tcp/22)".to_string());
    }
    for (name, rules) in SERVICES {
        if *name == key {
            let mut out = rules.to_vec();
            out.sort();
            out.dedup();
            return Ok(out);
        }
    }
    if let Some(rule) = parse_rule(&key) {
        return Ok(vec![rule]);
    }
    Err(format!(
        "unknown service or port '{}'. Try: {} or a port such as 22 or tcp/22",
        spec,
        service_names().join(", ")
    ))
}

/// Accept `tcp/22`, `22/tcp`, `udp/5353` or a bare port (TCP).
pub fn parse_rule(text: &str) -> Option<Rule> {
    let s = text.trim().to_ascii_lowercase();
    if s.is_empty() || s.contains(char::is_whitespace) {
        return None;
    }
    let (proto, port) = if let Some((a, b)) = s.split_once('/') {
        if let Some(p) = Proto::parse(a) {
            (p, b.parse::<u16>().ok()?)
        } else if let Some(p) = Proto::parse(b) {
            (p, a.parse::<u16>().ok()?)
        } else {
            return None;
        }
    } else {
        (Proto::Tcp, s.parse::<u16>().ok()?)
    };
    if port == 0 {
        return None;
    }
    Some(Rule { proto, port })
}

pub fn parse_allowed(text: &str) -> Vec<Rule> {
    let mut rules: Vec<Rule> = Vec::new();
    for line in text.lines() {
        let line = line.split('#').next().unwrap_or("").trim();
        if line.is_empty() {
            continue;
        }
        if let Some(rule) = parse_rule(line) {
            if !rules.contains(&rule) {
                rules.push(rule);
            }
        }
    }
    rules.sort();
    rules
}

pub fn format_allowed(rules: &[Rule]) -> String {
    let mut sorted: Vec<Rule> = rules.to_vec();
    sorted.sort();
    sorted.dedup();
    let mut out = String::from(
        "# Ports permanently allowed through olddeb-firewall.\n\
         # Managed by 'olddeb firewall allow|deny'; one rule per line.\n",
    );
    for r in sorted {
        out.push_str(&format!("{}\n", r));
    }
    out
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TempRule {
    pub id: String,
    pub rule: Rule,
    pub expires: u64,
}

pub fn parse_temp(text: &str) -> Vec<TempRule> {
    let mut out = Vec::new();
    for line in text.lines() {
        let mut parts = line.split_whitespace();
        let id = match parts.next() {
            Some(v) if !v.starts_with('#') => v,
            _ => continue,
        };
        let rule = match parts.next().and_then(parse_rule) {
            Some(r) => r,
            None => continue,
        };
        let expires = match parts.next().and_then(|v| v.parse::<u64>().ok()) {
            Some(e) => e,
            None => continue,
        };
        out.push(TempRule {
            id: id.to_string(),
            rule,
            expires,
        });
    }
    out
}

pub fn format_temp(entries: &[TempRule]) -> String {
    let mut out = String::new();
    for e in entries {
        out.push_str(&format!("{} {} {}\n", e.id, e.rule, e.expires));
    }
    out
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FwState {
    pub allowed: Vec<Rule>,
    pub temp: Vec<TempRule>,
}

impl FwState {
    /// Unique rules that need an accept statement, persistent first.
    pub fn effective_rules(&self) -> Vec<Rule> {
        let mut rules: Vec<Rule> = self.allowed.clone();
        for t in &self.temp {
            if !rules.contains(&t.rule) {
                rules.push(t.rule);
            }
        }
        rules.sort();
        rules.dedup();
        rules
    }

    pub fn is_allowed(&self, rule: Rule) -> bool {
        self.effective_rules().contains(&rule)
    }
}

fn write_atomic(path: &Path, content: &str) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| format!("could not create {}: {}", parent.display(), e))?;
    }
    let tmp = path.with_extension(format!(
        "{}.tmp{}",
        path.extension().and_then(|e| e.to_str()).unwrap_or("state"),
        std::process::id()
    ));
    fs::write(&tmp, content).map_err(|e| format!("could not write {}: {}", tmp.display(), e))?;
    fs::rename(&tmp, path).map_err(|e| {
        let _ = fs::remove_file(&tmp);
        format!("could not replace {}: {}", path.display(), e)
    })
}

/// Read allowed and temp state at `now` (expired temp rules are dropped).
pub fn read_state_at(persist_path: &Path, temp_path: &Path, now: u64) -> FwState {
    let allowed = fs::read_to_string(persist_path)
        .map(|t| parse_allowed(&t))
        .unwrap_or_default();
    let mut temp: Vec<TempRule> = fs::read_to_string(temp_path)
        .map(|t| parse_temp(&t))
        .unwrap_or_default()
        .into_iter()
        .filter(|e| e.expires > now)
        .collect();
    temp.sort_by(|a, b| a.expires.cmp(&b.expires).then(a.id.cmp(&b.id)));
    FwState { allowed, temp }
}

pub fn now_epoch() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

pub fn add_persistent_at(persist_path: &Path, rules: &[Rule]) -> Result<(), String> {
    let mut existing = fs::read_to_string(persist_path)
        .map(|t| parse_allowed(&t))
        .unwrap_or_default();
    for r in rules {
        if !existing.contains(r) {
            existing.push(*r);
        }
    }
    write_atomic(persist_path, &format_allowed(&existing))
}

pub fn add_temp_at(
    temp_path: &Path,
    rules: &[Rule],
    secs: u64,
    now: u64,
    id: &str,
) -> Result<u64, String> {
    if secs == 0 {
        return Err("temporary rules need a positive duration".to_string());
    }
    let mut entries: Vec<TempRule> = fs::read_to_string(temp_path)
        .map(|t| parse_temp(&t))
        .unwrap_or_default()
        .into_iter()
        .filter(|e| e.expires > now)
        .collect();
    let expires = now.saturating_add(secs);
    for r in rules {
        entries.retain(|e| e.rule != *r || e.id == id);
        entries.push(TempRule {
            id: id.to_string(),
            rule: *r,
            expires,
        });
    }
    write_atomic(temp_path, &format_temp(&entries))?;
    Ok(expires)
}

/// Remove matching rules from the persistent list and any temporary entries
/// for the same protocol/port. Returns how many distinct rules were removed.
pub fn remove_rules_at(
    persist_path: &Path,
    temp_path: &Path,
    rules: &[Rule],
    now: u64,
) -> Result<usize, String> {
    let mut allowed = fs::read_to_string(persist_path)
        .map(|t| parse_allowed(&t))
        .unwrap_or_default();
    let before = allowed.len();
    allowed.retain(|r| !rules.contains(r));
    let mut removed = before - allowed.len();
    write_atomic(persist_path, &format_allowed(&allowed))?;

    let mut temp: Vec<TempRule> = fs::read_to_string(temp_path)
        .map(|t| parse_temp(&t))
        .unwrap_or_default()
        .into_iter()
        .filter(|e| e.expires > now)
        .collect();
    let before_temp = temp.len();
    temp.retain(|e| !rules.contains(&e.rule));
    removed += before_temp - temp.len();
    write_atomic(temp_path, &format_temp(&temp))?;
    Ok(removed)
}

/// Remove one temporary rule set by id (its scheduled expiry fired).
pub fn expire_id_at(temp_path: &Path, id: &str, now: u64) -> Result<usize, String> {
    let entries: Vec<TempRule> = fs::read_to_string(temp_path)
        .map(|t| parse_temp(&t))
        .unwrap_or_default();
    let before = entries.iter().filter(|e| e.expires > now).count();
    let keep: Vec<TempRule> = entries
        .into_iter()
        .filter(|e| e.id != id && e.expires > now)
        .collect();
    write_atomic(temp_path, &format_temp(&keep))?;
    Ok(before.saturating_sub(keep.len()))
}

/// Build the complete nft script: the unchanged base file plus one accept
/// rule per allowed port, in the default-deny `inet filter input` chain.
pub fn build_ruleset(base: &str, rules: &[Rule]) -> String {
    let mut script = String::new();
    script.push_str(base.trim_end());
    script.push('\n');
    if !rules.is_empty() {
        let mut sorted: Vec<Rule> = rules.to_vec();
        sorted.sort();
        sorted.dedup();
        script.push_str("\n# Allowed by olddeb control center (olddeb firewall)\n");
        for r in sorted {
            script.push_str(&format!(
                "add rule inet filter input {} dport {} accept\n",
                r.proto.as_str(),
                r.port
            ));
        }
    }
    script
}

pub fn nft_path() -> Option<std::path::PathBuf> {
    find_program("nft", &["/usr/sbin", "/sbin"])
}

/// Load the base ruleset and every active allow rule in one nft transaction.
/// Returns the number of appended accept rules.
pub fn apply_ruleset_at(
    base_path: &Path,
    persist_path: &Path,
    temp_path: &Path,
    now: u64,
    nft: &Path,
) -> Result<usize, String> {
    let base = fs::read_to_string(base_path)
        .map_err(|e| format!("could not read {}: {}", base_path.display(), e))?;
    let state = read_state_at(persist_path, temp_path, now);
    let rules = state.effective_rules();
    let script = build_ruleset(&base, &rules);

    let mut child = Command::new(nft)
        .arg("-f")
        .arg("-")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("could not run {}: {}", nft.display(), e))?;
    use std::io::Write;
    if let Some(mut stdin) = child.stdin.take() {
        stdin
            .write_all(script.as_bytes())
            .map_err(|e| format!("could not send ruleset to nft: {}", e))?;
    }
    let out = child
        .wait_with_output()
        .map_err(|e| format!("nft did not finish: {}", e))?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr).trim().to_string();
        let stdout = String::from_utf8_lossy(&out.stdout).trim().to_string();
        let detail = if !err.is_empty() { err } else { stdout };
        return Err(format!("nft rejected the ruleset: {}", detail));
    }
    Ok(rules.len())
}

pub fn apply_default() -> Result<usize, String> {
    let nft = nft_path().ok_or_else(|| "nft not found (is nftables installed?)".to_string())?;
    apply_ruleset_at(
        Path::new(BASE_PATH),
        Path::new(PERSIST_PATH),
        Path::new(TEMP_PATH),
        now_epoch(),
        &nft,
    )
}

pub fn firewall_active() -> bool {
    match run_output("systemctl", &["is-active", "--quiet", "olddeb-firewall"]) {
        Ok(out) => out.status.success(),
        Err(_) => false,
    }
}

fn new_id(now: u64) -> String {
    let pid = std::process::id();
    format!("{:x}{:x}", now, pid)
}

/// Allow a target at runtime: either temporary (with scheduled expiry) or
/// permanent. Returns a human-readable status line.
pub fn cli_allow(
    spec: &str,
    temp_secs: Option<u64>,
    now: u64,
    persist_path: &Path,
    temp_path: &Path,
) -> Result<String, String> {
    let rules = resolve_target(spec)?;
    if let Some(secs) = temp_secs {
        let id = new_id(now);
        let expires = add_temp_at(temp_path, &rules, secs, now, &id)?;
        apply_default()?;
        schedule_expiry(&id, secs)?;
        Ok(format!(
            "Allowed {} temporarily for {} (expires at {}).",
            format_rules(&rules),
            crate::util::fmt_duration(secs),
            format_epoch(expires)
        ))
    } else {
        add_persistent_at(persist_path, &rules)?;
        apply_default()?;
        Ok(format!("Allowed {} (persistent).", format_rules(&rules)))
    }
}

pub fn cli_deny(
    spec: &str,
    now: u64,
    persist_path: &Path,
    temp_path: &Path,
) -> Result<String, String> {
    let rules = resolve_target(spec)?;
    let removed = remove_rules_at(persist_path, temp_path, &rules, now)?;
    apply_default()?;
    if removed == 0 {
        Ok(format!("{} was not allowed; firewall reloaded.", format_rules(&rules)))
    } else {
        Ok(format!("Blocked {} again.", format_rules(&rules)))
    }
}

pub fn format_rules(rules: &[Rule]) -> String {
    rules
        .iter()
        .map(|r| r.to_string())
        .collect::<Vec<_>>()
        .join(", ")
}

/// Format a unix timestamp as `HH:MM` local time is not available without a
/// timezone crate; show UTC with a clear marker plus the raw epoch.
pub fn format_epoch(epoch: u64) -> String {
    let secs_in_day = epoch % 86400;
    let h = secs_in_day / 3600;
    let m = (secs_in_day % 3600) / 60;
    format!("{:02}:{:02} UTC", h, m)
}

fn schedule_expiry(id: &str, secs: u64) -> Result<(), String> {
    let exe = std::env::current_exe()
        .ok()
        .filter(|p| p.is_file())
        .map(|p| p.to_string_lossy().to_string())
        .unwrap_or_else(|| "/usr/bin/olddeb".to_string());

    // Preferred: a transient systemd timer that survives closing the shell.
    let unit = format!("olddeb-fw-{}", id);
    let on_active = format!("--on-active={}s", secs);
    let used_systemd = Command::new("systemd-run")
        .args([
            "--quiet",
            "--collect",
            &format!("--unit={}", unit),
            &on_active,
            &exe,
            "firewall",
            "_expire",
            id,
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false);
    if used_systemd {
        return Ok(());
    }

    // Fallback (no systemd-run, e.g. a container or chroot): a detached
    // helper that sleeps and then removes the rule.
    Command::new(&exe)
        .args(["firewall", "_expire", id, "--sleep", &secs.to_string()])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| format!("could not schedule expiry: {}", e))?;
    Ok(())
}

pub fn sleep_secs(secs: u64) {
    std::thread::sleep(Duration::from_secs(secs));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temp_dir(tag: &str) -> std::path::PathBuf {
        let n = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let p = std::env::temp_dir().join(format!("olddeb-fw-{}-{}", tag, n));
        fs::create_dir_all(&p).unwrap();
        p
    }

    #[test]
    fn named_and_raw_targets_resolve() {
        assert_eq!(resolve_target("ssh").unwrap(), vec![tcp(22)]);
        assert_eq!(
            resolve_target("samba").unwrap(),
            vec![tcp(139), tcp(445), udp(137), udp(138)]
        );
        assert_eq!(
            resolve_target("dns").unwrap(),
            vec![tcp(53), udp(53)]
        );
        assert_eq!(resolve_target("22").unwrap(), vec![tcp(22)]);
        assert_eq!(resolve_target("tcp/22").unwrap(), vec![tcp(22)]);
        assert_eq!(resolve_target("22/tcp").unwrap(), vec![tcp(22)]);
        assert_eq!(resolve_target("5353/udp").unwrap(), vec![udp(5353)]);
        assert!(resolve_target("0").is_err());
        assert!(resolve_target("99999").is_err());
        assert!(resolve_target("bogus").is_err());
        assert_eq!(parse_rule("tcp 22"), None);
    }

    #[test]
    fn allowed_file_roundtrips_sorted() {
        let text = format_allowed(&[tcp(443), udp(5353), tcp(22), tcp(443)]);
        assert!(text.contains("# Ports permanently allowed"));
        let rules = parse_allowed(&text);
        assert_eq!(rules, vec![tcp(22), tcp(443), udp(5353)]);
        assert!(parse_allowed("garbage\n# c\n22\n").contains(&tcp(22)));
    }

    #[test]
    fn temp_rules_expire() {
        let p = temp_dir("expire");
        let temp = p.join("temp");
        add_temp_at(&temp, &[tcp(22)], 60, 1000, "a1").unwrap();
        add_temp_at(&temp, &[tcp(80)], 600, 1000, "b2").unwrap();
        let state = read_state_at(&p.join("allowed"), &temp, 1010);
        assert_eq!(state.temp.len(), 2);
        let state = read_state_at(&p.join("allowed"), &temp, 1061);
        assert_eq!(state.temp.len(), 1);
        assert_eq!(state.temp[0].rule, tcp(80));
        assert_eq!(state.effective_rules(), vec![tcp(80)]);
        assert_eq!(expire_id_at(&temp, "b2", 1061).unwrap(), 1);
        assert!(read_state_at(&p.join("allowed"), &temp, 1061).temp.is_empty());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn persistent_allow_and_deny() {
        let p = temp_dir("allow");
        let allowed = p.join("allowed");
        let temp = p.join("temp");
        add_persistent_at(&allowed, &[tcp(22)]).unwrap();
        add_persistent_at(&allowed, &[tcp(22), tcp(80)]).unwrap();
        add_temp_at(&temp, &[udp(5353)], 300, 5000, "x").unwrap();
        let state = read_state_at(&allowed, &temp, 5001);
        assert_eq!(state.allowed, vec![tcp(22), tcp(80)]);
        assert_eq!(state.temp.len(), 1);
        assert_eq!(state.effective_rules(), vec![tcp(22), tcp(80), udp(5353)]);

        let removed = remove_rules_at(&allowed, &temp, &[tcp(22)], 5001).unwrap();
        assert_eq!(removed, 1);
        let state = read_state_at(&allowed, &temp, 5001);
        assert_eq!(state.allowed, vec![tcp(80)]);
        // Removing a temp rule by port clears the temp entry too.
        let removed = remove_rules_at(&allowed, &temp, &[udp(5353)], 5001).unwrap();
        assert_eq!(removed, 1);
        assert!(read_state_at(&allowed, &temp, 5001).temp.is_empty());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn ruleset_appends_accept_rules_after_base() {
        let base = "flush ruleset\n\ntable inet filter {\n    chain input {\n        type filter hook input priority filter; policy drop;\n    }\n}\n";
        let script = build_ruleset(base, &[tcp(22), udp(5353), tcp(22)]);
        assert!(script.starts_with("flush ruleset"));
        assert!(script.contains("add rule inet filter input tcp dport 22 accept"));
        assert!(script.contains("add rule inet filter input udp dport 5353 accept"));
        assert_eq!(script.matches("dport 22").count(), 1);
        assert_eq!(build_ruleset(base, &[]).trim_end(), base.trim_end());
    }

    #[test]
    fn reasons_about_epoch_time() {
        assert_eq!(format_epoch(0), "00:00 UTC");
        assert_eq!(format_epoch(3600 + 2 * 60), "01:02 UTC");
    }
}
