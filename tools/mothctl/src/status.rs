//! System status for `mothctl status`, `mothctl status --json` and the TUI.

use std::fs;
use std::path::Path;

use crate::fw::{self, FwState, Rule, TempRule};
use crate::mem::{self, MemInfo, ZramInfo};
use crate::util::{human_bytes, human_kb};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PersistState {
    pub live: bool,
    pub active: bool,
    pub device: Option<String>,
    pub note: String,
}

#[derive(Debug, Clone)]
pub struct Status {
    pub arch: String,
    pub machine: String,
    pub sse2: bool,
    pub cpu_model: String,
    pub live: bool,
    pub persist: PersistState,
    pub mem: Option<MemInfo>,
    pub zram: Option<ZramInfo>,
    pub eo_args: String,
    pub eo_running: bool,
    pub fw: FwState,
    pub fw_active: bool,
    pub now: u64,
}

pub fn arch_label() -> (String, String) {
    #[cfg(target_arch = "x86_64")]
    {
        ("amd64".to_string(), "x86_64".to_string())
    }
    #[cfg(target_arch = "x86")]
    {
        ("i386".to_string(), "i686".to_string())
    }
    #[cfg(not(any(target_arch = "x86_64", target_arch = "x86")))]
    {
        (std::env::consts::ARCH.to_string(), std::env::consts::ARCH.to_string())
    }
}

/// Return `(model name, has sse2)` from `/proc/cpuinfo` text.
pub fn parse_cpuinfo(text: &str) -> (String, bool) {
    let mut model = String::new();
    let mut sse2 = false;
    for line in text.lines() {
        let (key, value) = match line.split_once(':') {
            Some((k, v)) => (k.trim(), v.trim()),
            None => continue,
        };
        if key == "model name" && model.is_empty() {
            model = value.to_string();
        }
        if key == "flags" && value.split_whitespace().any(|f| f == "sse2") {
            sse2 = true;
        }
    }
    (model, sse2)
}

/// True when the kernel command line asks live-boot for persistence.
pub fn cmdline_wants_persistence(cmdline: &str) -> bool {
    let mut wants = false;
    for word in cmdline.split_whitespace() {
        if word == "nopersistence" {
            return false;
        }
        if word == "persistence" {
            wants = true;
        }
    }
    wants
}

/// Find the mounted persistence media from `/proc/mounts` text. live-boot
/// mounts it below `/run/live/persistence/`.
pub fn find_persistence_mount(mounts: &str) -> Option<(String, String)> {
    for line in mounts.lines() {
        let mut parts = line.split_whitespace();
        let source = parts.next()?;
        let target = match parts.next() {
            Some(t) => t,
            None => continue,
        };
        let fstype = parts.next().unwrap_or("");
        if fstype == "tmpfs" || fstype == "overlay" || fstype == "proc" || fstype == "sysfs" {
            continue;
        }
        if target.starts_with("/run/live/persistence/") {
            return Some((source.to_string(), target.to_string()));
        }
    }
    None
}

pub fn persist_state_from(
    cmdline: &str,
    mounts: &str,
    live: bool,
) -> PersistState {
    if !live {
        return PersistState {
            live: false,
            active: false,
            device: None,
            note: "installed system (persistence is a live-medium feature)".to_string(),
        };
    }
    if let Some((source, _target)) = find_persistence_mount(mounts) {
        return PersistState {
            live: true,
            active: true,
            device: Some(source.clone()),
            note: format!("active on {}", source),
        };
    }
    if !cmdline_wants_persistence(cmdline) {
        return PersistState {
            live: true,
            active: false,
            device: None,
            note: "live medium booted without the 'persistence' parameter".to_string(),
        };
    }
    PersistState {
        live: true,
        active: false,
        device: None,
        note: "RAM only - no persistence partition found (run: sudo mothctl persist-setup)"
            .to_string(),
    }
}

pub fn collect_status() -> Status {
    let (arch, machine) = arch_label();
    let cpuinfo = fs::read_to_string("/proc/cpuinfo").unwrap_or_default();
    let (cpu_model, mut sse2) = parse_cpuinfo(&cpuinfo);
    if machine == "x86_64" {
        sse2 = true;
    }
    let live = Path::new("/run/live").is_dir();
    let cmdline = fs::read_to_string("/proc/cmdline").unwrap_or_default();
    let mounts = fs::read_to_string("/proc/mounts").unwrap_or_default();
    let persist = persist_state_from(&cmdline, &mounts, live);
    let mem = mem::collect_meminfo();
    let zram = mem::read_zram(Path::new("/sys/block"));
    let eo_args = mem::collect_earlyoom_args();
    let eo_running = mem::earlyoom_running(Path::new("/proc"));
    let now = fw::now_epoch();
    let fw_state = fw::read_state_at(
        Path::new(fw::PERSIST_PATH),
        Path::new(fw::TEMP_PATH),
        now,
    );
    let fw_active = fw::firewall_active();
    Status {
        arch,
        machine,
        sse2,
        cpu_model,
        live,
        persist,
        mem,
        zram,
        eo_args,
        eo_running,
        fw: fw_state,
        fw_active,
        now,
    }
}

fn percent_of(total: u64, part: u64) -> u64 {
    if total == 0 {
        0
    } else {
        part.saturating_mul(100) / total
    }
}

pub fn doc_title() -> &'static str {
    "MOTH OS 13 (bookworm) control center"
}

/// Plain-text status (non-interactive output and `mothctl status`).
pub fn render_text(s: &Status) -> String {
    let mut lines: Vec<String> = Vec::new();
    lines.push(doc_title().to_string());
    lines.push(format!(
        "  {:<12} {}",
        "System:",
        if s.live {
            "live session (runs from RAM)"
        } else {
            "installed system"
        }
    ));
    let mut arch = format!("{} ({}) - SSE2: {}", s.arch, s.machine, if s.sse2 { "yes" } else { "no" });
    if !s.cpu_model.is_empty() {
        let model = if s.cpu_model.len() > 52 {
            format!("{}...", &s.cpu_model[..49])
        } else {
            s.cpu_model.clone()
        };
        arch.push_str(&format!(" - {}", model));
    }
    lines.push(format!("  {:<12} {}", "Arch:", arch));
    match &s.mem {
        Some(m) => {
            let used = m.total_kb.saturating_sub(m.available_kb);
            lines.push(format!(
                "  {:<12} {} used of {} - {} available ({}%)",
                "Memory:",
                human_kb(used),
                human_kb(m.total_kb),
                human_kb(m.available_kb),
                m.available_percent()
            ));
            match &s.zram {
                Some(z) => {
                    let ratio = z
                        .ratio()
                        .map(|r| format!("{:.1}x", r))
                        .unwrap_or_else(|| "empty".to_string());
                    lines.push(format!(
                        "  {:<12} {} compression - {} -> {} (saved {})",
                        format!("{}:", z.name),
                        ratio,
                        human_bytes(z.orig_bytes),
                        human_bytes(z.compr_bytes),
                        human_bytes(z.saved_bytes())
                    ));
                }
                None => lines.push(format!("  {:<12} not active", "zram:")),
            }
            let eo = if s.eo_args.is_empty() {
                "(defaults)".to_string()
            } else {
                s.eo_args.clone()
            };
            lines.push(format!(
                "  {:<12} {} ({})",
                "earlyoom:",
                if s.eo_running { "running" } else { "not running" },
                eo
            ));
        }
        None => {
            lines.push(format!("  {:<12} unavailable", "Memory:"));
        }
    }
    let mut fw_line = format!(
        "{} - allowed: {}",
        if s.fw_active { "active, default-deny inbound" } else { "not loaded (or inactive)" },
        if s.fw.allowed.is_empty() {
            "none".to_string()
        } else {
            fw::format_rules(&s.fw.allowed)
        }
    );
    if !s.fw.temp.is_empty() {
        let temp: Vec<String> = s
            .fw
            .temp
            .iter()
            .map(|t| {
                let left = t.expires.saturating_sub(s.now);
                format!("{} ({} left)", t.rule, crate::util::fmt_duration(left))
            })
            .collect();
        fw_line.push_str(&format!(" - temporary: {}", temp.join(", ")));
    }
    lines.push(format!("  {:<12} {}", "Firewall:", fw_line));
    let persist_line = if s.persist.active {
        format!(
            "active on {} ({})",
            s.persist.device.as_deref().unwrap_or("?"),
            s.persist.note
        )
    } else if s.persist.live {
        format!("inactive - {}", s.persist.note)
    } else {
        s.persist.note.clone()
    };
    lines.push(format!("  {:<12} {}", "Persistence:", persist_line));
    lines.join("\n")
}

fn json_escape(text: &str) -> String {
    let mut out = String::new();
    for ch in text.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

/// Machine-readable snapshot for scripts (`mothctl status --json`).
pub fn render_json(s: &Status) -> String {
    let mut out = String::from("{");
    out.push_str(&format!("\"arch\":\"{}\",", json_escape(&s.arch)));
    out.push_str(&format!("\"machine\":\"{}\",", json_escape(&s.machine)));
    out.push_str(&format!("\"sse2\":{},", s.sse2));
    out.push_str(&format!("\"cpu_model\":\"{}\",", json_escape(&s.cpu_model)));
    out.push_str(&format!("\"live\":{},", s.live));
    out.push_str("\"persistence\":{");
    out.push_str(&format!("\"active\":{},\"device\":", s.persist.active));
    match &s.persist.device {
        Some(d) => out.push_str(&format!("\"{}\"", json_escape(d))),
        None => out.push_str("null"),
    }
    out.push_str(&format!(",\"note\":\"{}\"}}", json_escape(&s.persist.note)));
    out.push_str(",\"memory\":");
    match &s.mem {
        Some(m) => {
            out.push_str(&format!(
                "{{\"total_kb\":{},\"available_kb\":{},\"free_kb\":{},\"swap_total_kb\":{},\"swap_free_kb\":{},\"used_percent\":{}}}",
                m.total_kb, m.available_kb, m.free_kb, m.swap_total_kb, m.swap_free_kb, m.used_percent()
            ));
        }
        None => out.push_str("null"),
    }
    out.push_str(",\"zram\":");
    match &s.zram {
        Some(z) => {
            out.push_str(&format!(
                "{{\"name\":\"{}\",\"orig_bytes\":{},\"compr_bytes\":{},\"ratio\":",
                json_escape(&z.name), z.orig_bytes, z.compr_bytes
            ));
            match z.ratio() {
                Some(r) => out.push_str(&format!("{:.3}", r)),
                None => out.push_str("null"),
            }
            out.push_str("}");
        }
        None => out.push_str("null"),
    }
    out.push_str(&format!(
        ",\"earlyoom\":{{\"running\":{},\"args\":\"{}\"}}",
        s.eo_running,
        json_escape(&s.eo_args)
    ));
    out.push_str(&format!(
        ",\"firewall\":{{\"active\":{},\"allowed\":[",
        s.fw_active
    ));
    out.push_str(
        &s.fw
            .allowed
            .iter()
            .map(|r| format!("\"{}\"", r))
            .collect::<Vec<_>>()
            .join(","),
    );
    out.push_str("],\"temporary\":[");
    out.push_str(
        &s.fw
            .temp
            .iter()
            .map(|t| {
                format!(
                    "{{\"rule\":\"{}\",\"expires\":{}}}",
                    t.rule, t.expires
                )
            })
            .collect::<Vec<_>>()
            .join(","),
    );
    out.push_str("]}}");
    out.push_str(&format!(",\"generated_at\":{}", s.now));
    out.push('}');
    out
}

#[allow(dead_code)]
pub fn rule_list_text(rules: &[Rule]) -> String {
    if rules.is_empty() {
        "none".to_string()
    } else {
        fw::format_rules(rules)
    }
}

#[allow(dead_code)]
pub fn temp_remaining(entry: &TempRule, now: u64) -> String {
    crate::util::fmt_duration(entry.expires.saturating_sub(now))
}

#[allow(dead_code)]
fn _unused_percent(total: u64, part: u64) -> u64 {
    percent_of(total, part)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cpuinfo_reads_model_and_sse2() {
        let info = "processor\t: 0\nmodel name\t: Intel(R) Pentium(R) M\nflags\t\t: fpu vme de sse sse2\n";
        let (model, sse2) = parse_cpuinfo(info);
        assert_eq!(model, "Intel(R) Pentium(R) M");
        assert!(sse2);
        let (_, sse2) = parse_cpuinfo("model name : AMD K6\nflags : fpu sse\n");
        assert!(!sse2);
    }

    #[test]
    fn persistence_detection() {
        assert!(cmdline_wants_persistence("ro quiet persistence live-media-path=/live"));
        assert!(!cmdline_wants_persistence("ro quiet persistence-encryption=none"));
        assert!(!cmdline_wants_persistence("ro quiet nopersistence"));
        let mounts = "\
/dev/sdb1 /run/live/persistence/sdb1 ext4 rw,noatime 0 0
overlay / overlay rw,lowerdir=/a,upperdir=/b 0 0
";
        let (src, tgt) = find_persistence_mount(mounts).unwrap();
        assert_eq!(src, "/dev/sdb1");
        assert_eq!(tgt, "/run/live/persistence/sdb1");
        assert!(find_persistence_mount("tmpfs /run/live/overlay tmpfs rw 0 0").is_none());

        let s = persist_state_from("persistence", mounts, true);
        assert!(s.active);
        assert_eq!(s.device.as_deref(), Some("/dev/sdb1"));

        let s = persist_state_from("persistence", "", true);
        assert!(!s.active);
        assert!(s.live);
        let s = persist_state_from("persistence", mounts, false);
        assert!(!s.active);
        assert!(!s.live);
    }

    fn sample_status() -> Status {
        Status {
            arch: "amd64".into(),
            machine: "x86_64".into(),
            sse2: true,
            cpu_model: "Intel \"Test\" CPU".into(),
            live: true,
            persist: PersistState {
                live: true,
                active: false,
                device: None,
                note: "RAM only".into(),
            },
            mem: Some(MemInfo {
                total_kb: 2_000_000,
                available_kb: 1_500_000,
                free_kb: 300_000,
                swap_total_kb: 1_000_000,
                swap_free_kb: 900_000,
            }),
            zram: Some(ZramInfo {
                name: "zram0".into(),
                orig_bytes: 200 * 1024 * 1024,
                compr_bytes: 100 * 1024 * 1024,
                mem_used_bytes: 0,
            }),
            eo_args: "-m 5 -s 5".into(),
            eo_running: true,
            fw: FwState {
                allowed: vec![crate::fw::parse_rule("22").unwrap()],
                temp: vec![TempRule {
                    id: "abc".into(),
                    rule: crate::fw::parse_rule("udp/5353").unwrap(),
                    expires: 1010,
                }],
            },
            fw_active: true,
            now: 1000,
        }
    }

    #[test]
    fn text_and_json_render() {
        let s = sample_status();
        let text = render_text(&s);
        assert!(text.contains("amd64 (x86_64) - SSE2: yes"));
        assert!(text.contains("zram0:"));
        assert!(text.contains("2.0x"));
        assert!(text.contains("active, default-deny inbound"));
        assert!(text.contains("tcp/22"));
        assert!(text.contains("udp/5353 (10s left)"));
        assert!(text.contains("Persistence:"));
        let json = render_json(&s);
        assert!(json.starts_with('{') && json.ends_with('}'));
        assert!(json.contains("\"arch\":\"amd64\""));
        assert!(json.contains("\"cpu_model\":\"Intel \\\"Test\\\" CPU\""));
        assert!(json.contains("\"usable\":") == false);
        assert!(json.contains("\"ratio\":2.000"));
        assert!(json.contains("\"allowed\":[\"tcp/22\"]"));
        assert!(json.contains("\"temporary\":[{\"rule\":\"udp/5353\",\"expires\":1010}]"));
        assert!(json.contains("\"active\":false,\"device\":null"));
    }
}
