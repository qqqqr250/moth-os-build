//! Memory, zram, earlyoom and per-process RSS readers.
//!
//! Everything reads plain `/proc` and `/sys` text files, so the pure parsing
//! helpers can be unit-tested against fixtures on any host.

use std::fs;
use std::path::Path;

use crate::util::human_bytes;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MemInfo {
    pub total_kb: u64,
    pub available_kb: u64,
    pub free_kb: u64,
    pub swap_total_kb: u64,
    pub swap_free_kb: u64,
}

impl MemInfo {
    pub fn used_percent(&self) -> u8 {
        if self.total_kb == 0 {
            return 0;
        }
        let used = self.total_kb.saturating_sub(self.available_kb);
        ((used * 100 + self.total_kb / 2) / self.total_kb).min(100) as u8
    }

    pub fn available_percent(&self) -> u8 {
        if self.total_kb == 0 {
            return 0;
        }
        ((self.available_kb * 100) / self.total_kb).min(100) as u8
    }

    pub fn swap_used_kb(&self) -> u64 {
        self.swap_total_kb.saturating_sub(self.swap_free_kb)
    }
}

pub fn parse_meminfo(text: &str) -> Option<MemInfo> {
    let mut total = None;
    let mut available = None;
    let mut free = None;
    let mut swap_total = Some(0u64);
    let mut swap_free = Some(0u64);
    let mut buffers = 0u64;
    let mut cached = 0u64;
    for line in text.lines() {
        let mut parts = line.split_whitespace();
        let key = match parts.next() {
            Some(k) => k.trim_end_matches(':'),
            None => continue,
        };
        let value: Option<u64> = parts.next().and_then(|v| v.parse().ok());
        match key {
            "MemTotal" => total = value,
            "MemAvailable" => available = value,
            "MemFree" => free = value,
            "Buffers" => buffers = value.unwrap_or(0),
            "Cached" => cached = value.unwrap_or(0),
            "SwapTotal" => swap_total = value,
            "SwapFree" => swap_free = value,
            _ => {}
        }
    }
    let total = total?;
    let free = free.unwrap_or(0);
    let available = available.unwrap_or_else(|| free.saturating_add(buffers).saturating_add(cached));
    Some(MemInfo {
        total_kb: total,
        available_kb: available.min(total),
        free_kb: free,
        swap_total_kb: swap_total.unwrap_or(0),
        swap_free_kb: swap_free.unwrap_or(0),
    })
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ZramInfo {
    pub name: String,
    pub orig_bytes: u64,
    pub compr_bytes: u64,
    pub mem_used_bytes: u64,
}

impl ZramInfo {
    /// Original / compressed ratio. `None` when no data has been stored yet.
    pub fn ratio(&self) -> Option<f64> {
        if self.compr_bytes == 0 {
            None
        } else {
            Some(self.orig_bytes as f64 / self.compr_bytes as f64)
        }
    }

    pub fn saved_bytes(&self) -> u64 {
        self.orig_bytes.saturating_sub(self.compr_bytes)
    }
}

/// `/sys/block/zram0/mm_stat`:
/// `orig_data_size compr_data_size mem_used_total mem_limit mem_used_max
///  same_pages pages_compacted huge_pages`
pub fn parse_mm_stat(name: &str, text: &str) -> Option<ZramInfo> {
    let mut nums = text.split_whitespace().filter_map(|v| v.parse::<u64>().ok());
    let orig = nums.next()?;
    let compr = nums.next()?;
    let mem_used = nums.next().unwrap_or(0);
    Some(ZramInfo {
        name: name.to_string(),
        orig_bytes: orig,
        compr_bytes: compr,
        mem_used_bytes: mem_used,
    })
}

pub fn read_zram(sys_block: &Path) -> Option<ZramInfo> {
    let entries = fs::read_dir(sys_block).ok()?;
    let mut names: Vec<String> = entries
        .filter_map(|e| e.ok())
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| n.starts_with("zram"))
        .collect();
    names.sort();
    for name in names {
        let mm = sys_block.join(&name).join("mm_stat");
        if let Ok(text) = fs::read_to_string(&mm) {
            if let Some(info) = parse_mm_stat(&name, &text) {
                return Some(info);
            }
        }
    }
    None
}

/// Extract `EARLYOOM_ARGS` from `/etc/default/earlyoom` (quotes stripped).
pub fn parse_earlyoom_args(text: &str) -> String {
    for line in text.lines() {
        let line = line.trim();
        if let Some(rest) = line.strip_prefix("EARLYOOM_ARGS=") {
            let rest = rest.trim();
            let unquoted = if rest.len() >= 2
                && ((rest.starts_with('"') && rest.ends_with('"'))
                    || (rest.starts_with('\'') && rest.ends_with('\'')))
            {
                &rest[1..rest.len() - 1]
            } else {
                rest
            };
            return unquoted.trim().to_string();
        }
    }
    String::new()
}

/// Names of all processes currently visible in a `/proc`-style tree.
pub fn proc_comm_names(proc_root: &Path) -> Vec<String> {
    let mut names = Vec::new();
    let entries = match fs::read_dir(proc_root) {
        Ok(e) => e,
        Err(_) => return names,
    };
    for entry in entries.flatten() {
        let name = entry.file_name();
        let Some(name) = name.to_str() else { continue };
        if !name.chars().all(|c| c.is_ascii_digit()) {
            continue;
        }
        if let Ok(comm) = fs::read_to_string(entry.path().join("comm")) {
            names.push(comm.trim().to_string());
        }
    }
    names
}

pub fn earlyoom_running(proc_root: &Path) -> bool {
    proc_comm_names(proc_root).iter().any(|n| n == "earlyoom")
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProcMem {
    pub pid: u32,
    pub rss_kb: u64,
    pub name: String,
}

/// Parse `VmRSS:` from `/proc/<pid>/status`.
pub fn parse_status_rss_kb(text: &str) -> Option<u64> {
    for line in text.lines() {
        if let Some(rest) = line.strip_prefix("VmRSS:") {
            let mut parts = rest.split_whitespace();
            let value = parts.next()?.parse::<u64>().ok()?;
            return Some(value);
        }
    }
    None
}

fn process_name(proc_root: &Path, pid: &str) -> String {
    let dir = proc_root.join(pid);
    if let Ok(raw) = fs::read(dir.join("cmdline")) {
        let joined = raw
            .split(|b| *b == 0)
            .filter(|part| !part.is_empty())
            .map(|part| String::from_utf8_lossy(part).to_string())
            .collect::<Vec<_>>()
            .join(" ");
        if !joined.trim().is_empty() {
            return joined.trim().to_string();
        }
    }
    if let Ok(comm) = fs::read_to_string(dir.join("comm")) {
        let comm = comm.trim();
        if !comm.is_empty() {
            return comm.to_string();
        }
    }
    let _ = pid;
    "?".to_string()
}

/// Top processes by resident set size, largest first. `proc_root` is
/// `/proc` normally and a fixture directory in tests.
pub fn top_processes(proc_root: &Path, limit: usize) -> Vec<ProcMem> {
    let mut out: Vec<ProcMem> = Vec::new();
    let entries = match fs::read_dir(proc_root) {
        Ok(e) => e,
        Err(_) => return out,
    };
    for entry in entries.flatten() {
        let name = entry.file_name();
        let Some(name) = name.to_str() else { continue };
        if !name.chars().all(|c| c.is_ascii_digit()) {
            continue;
        }
        let Ok(pid) = name.parse::<u32>() else { continue };
        let Ok(status) = fs::read_to_string(entry.path().join("status")) else {
            continue;
        };
        let Some(rss_kb) = parse_status_rss_kb(&status) else {
            continue;
        };
        if rss_kb == 0 {
            continue;
        }
        out.push(ProcMem {
            pid,
            rss_kb,
            name: process_name(proc_root, name),
        });
    }
    out.sort_by(|a, b| b.rss_kb.cmp(&a.rss_kb).then(a.pid.cmp(&b.pid)));
    out.truncate(limit);
    out
}

/// Ask the kernel to drop clean page cache (equivalent to `echo 1 >
/// /proc/sys/vm/drop_caches`). Never drops dirty pages, so no data is lost.
pub fn drop_page_cache(drop_caches_path: &Path) -> Result<(), String> {
    fs::write(drop_caches_path, "1\n")
        .map_err(|e| format!("could not drop page cache: {}", e))
}

pub fn collect_meminfo() -> Option<MemInfo> {
    parse_meminfo(&fs::read_to_string("/proc/meminfo").ok()?)
}

pub fn collect_earlyoom_args() -> String {
    fs::read_to_string("/etc/default/earlyoom")
        .map(|t| parse_earlyoom_args(&t))
        .unwrap_or_default()
}

/// One-line summary used by `olddeb status` and the control-center TUI.
pub fn memory_detail_lines(mem: &MemInfo, zram: Option<&ZramInfo>, eo_args: &str, eo_running: bool) -> Vec<String> {
    let mut lines = Vec::new();
    lines.push(format!(
        "{} used / {} total ({} available, {}%)",
        human_bytes(mem.total_kb.saturating_sub(mem.available_kb) * 1024),
        human_bytes(mem.total_kb * 1024),
        human_bytes(mem.available_kb * 1024),
        mem.available_percent()
    ));
    match zram {
        Some(z) => {
            let ratio = z
                .ratio()
                .map(|r| format!("{:.1}x", r))
                .unwrap_or_else(|| "empty".to_string());
            lines.push(format!(
                "{}: {} compression, {} -> {} (saved {})",
                z.name,
                ratio,
                human_bytes(z.orig_bytes),
                human_bytes(z.compr_bytes),
                human_bytes(z.saved_bytes())
            ));
        }
        None => lines.push("zram: not active".to_string()),
    }
    let eo = if eo_args.is_empty() {
        "(defaults)".to_string()
    } else {
        eo_args.to_string()
    };
    lines.push(format!(
        "earlyoom: {} ({})",
        if eo_running { "running" } else { "not running" },
        eo
    ));
    if mem.swap_total_kb > 0 {
        lines.push(format!(
            "swap used: {} of {}",
            human_bytes(mem.swap_used_kb() * 1024),
            human_bytes(mem.swap_total_kb * 1024)
        ));
    }
    lines
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    const MEMINFO: &str = "\
MemTotal:        1975620 kB
MemFree:          204800 kB
MemAvailable:    1310720 kB
Buffers:           51200 kB
Cached:           921600 kB
SwapTotal:        987808 kB
SwapFree:         487808 kB
";

    #[test]
    fn meminfo_parses() {
        let m = parse_meminfo(MEMINFO).unwrap();
        assert_eq!(m.total_kb, 1_975_620);
        assert_eq!(m.available_kb, 1_310_720);
        assert_eq!(m.swap_total_kb, 987_808);
        assert_eq!(m.swap_used_kb(), 500_000);
        assert_eq!(m.available_percent(), 66);
        assert_eq!(m.used_percent(), 34);
    }

    #[test]
    fn meminfo_falls_back_to_free_plus_caches() {
        let text = "MemTotal: 1000 kB\nMemFree: 300 kB\nBuffers: 100 kB\nCached: 200 kB\n";
        let m = parse_meminfo(text).unwrap();
        assert_eq!(m.available_kb, 600);
        assert!(parse_meminfo("garbage").is_none());
    }

    #[test]
    fn zram_stats_parse_and_ratio() {
        let z = parse_mm_stat("zram0", "104857600 41943040 50331648 0 50331648 100 7 0\n").unwrap();
        assert_eq!(z.orig_bytes, 104_857_600);
        assert_eq!(z.compr_bytes, 41_943_040);
        assert!((z.ratio().unwrap() - 2.5).abs() < 0.001);
        assert_eq!(z.saved_bytes(), 62_914_560);
        let empty = parse_mm_stat("zram0", "0 0 0 0 0 0 0 0").unwrap();
        assert!(empty.ratio().is_none());
    }

    #[test]
    fn earlyoom_args_strip_quotes() {
        assert_eq!(parse_earlyoom_args("EARLYOOM_ARGS=\"-m 5 -s 5\"\n"), "-m 5 -s 5");
        assert_eq!(parse_earlyoom_args("# c\nEARLYOOM_ARGS='-m 10'\n"), "-m 10");
        assert_eq!(parse_earlyoom_args(""), "");
    }

    fn temp_dir(tag: &str) -> std::path::PathBuf {
        let n = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let p = std::env::temp_dir().join(format!("olddeb-test-{}-{}", tag, n));
        fs::create_dir_all(&p).unwrap();
        p
    }

    #[test]
    fn top_processes_sorted_and_named() {
        let root = temp_dir("proc");
        for (pid, rss, name, comm) in [
            ("10", 1024, "firefox --new-window", "firefox"),
            ("20", 8192, "", "big"),
            ("30", 0, "idle", "idle"),
        ] {
            let d = root.join(pid);
            fs::create_dir_all(&d).unwrap();
            fs::write(d.join("status"), format!("Name:\t{}\nVmRSS:\t   {} kB\n", comm, rss)).unwrap();
            fs::write(d.join("comm"), format!("{}\n", comm)).unwrap();
            if !name.is_empty() {
                fs::write(d.join("cmdline"), name.replace(' ', "\0")).unwrap();
            }
        }
        let top = top_processes(&root, 5);
        assert_eq!(top.len(), 2);
        assert_eq!(top[0].pid, 20);
        assert_eq!(top[0].name, "big");
        assert_eq!(top[1].name, "firefox --new-window");
        assert!(earlyoom_running(&root) == false);
        fs::write(root.join("20").join("comm"), "earlyoom\n").unwrap();
        assert!(earlyoom_running(&root));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn drop_cache_writes_one() {
        let root = temp_dir("drop");
        let p = root.join("drop_caches");
        fs::write(&p, "0\n").unwrap();
        drop_page_cache(&p).unwrap();
        assert_eq!(fs::read_to_string(&p).unwrap().trim(), "1");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn detail_lines_cover_states() {
        let m = parse_meminfo(MEMINFO).unwrap();
        let z = ZramInfo {
            name: "zram0".into(),
            orig_bytes: 200 * 1024 * 1024,
            compr_bytes: 100 * 1024 * 1024,
            mem_used_bytes: 0,
        };
        let lines = memory_detail_lines(&m, Some(&z), "-m 5 -s 5", true);
        assert!(lines[0].contains("available"));
        assert!(lines[1].contains("2.0x"));
        assert!(lines[1].contains("saved 100 MB"));
        assert!(lines[2].contains("running"));
        let lines = memory_detail_lines(&m, None, "", false);
        assert!(lines[1].contains("not active"));
        assert!(lines[2].contains("not running"));
    }
}
