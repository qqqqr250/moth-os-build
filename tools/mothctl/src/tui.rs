//! Interactive control center (the default `mothctl` with no arguments when
//! run on a terminal). Pure std + ANSI escapes; raw keyboard mode is switched
//! with `stty` so no termios layout is hard-coded per architecture.

#[cfg(unix)]
use std::io::{self, Read, Write};
#[cfg(unix)]
use std::path::Path;

use crate::fw;
use crate::mem;
use crate::ssh;
use crate::status::{self, Status};
use crate::util;

pub const VERSION: &str = crate::util::MOTH_VERSION;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Key {
    Quit,
    Refresh,
    Up,
    Down,
    Enter,
    Char(char),
    Other,
}

/// Pure parser for the bytes read from a raw terminal. `Esc` alone is handled
/// by the caller's timeout so this takes a complete sequence chunk.
pub fn parse_key_bytes(bytes: &[u8]) -> Key {
    if bytes.is_empty() {
        return Key::Other;
    }
    if bytes[0] == 0x1b {
        return match bytes {
            [0x1b, b'[', b'A'] | [0x1b, b'O', b'A'] => Key::Up,
            [0x1b, b'[', b'B'] | [0x1b, b'O', b'B'] => Key::Down,
            [0x1b, b'[', b'C'] | [0x1b, b'O', b'C'] => Key::Other,
            [0x1b, b'[', b'D'] | [0x1b, b'O', b'D'] => Key::Other,
            [0x1b] => Key::Quit,
            _ => Key::Other,
        };
    }
    match bytes[0] {
        b'\r' | b'\n' => Key::Enter,
        b'q' | b'Q' | 0x03 => Key::Quit,
        b'r' | b'R' => Key::Refresh,
        b'k' | b'K' => Key::Up,
        b'j' | b'J' => Key::Down,
        c if c.is_ascii_graphic() => Key::Char(c as char),
        _ => Key::Other,
    }
}

#[derive(Debug, Clone)]
pub struct TuiModel {
    pub selected: usize,
    pub message: String,
}

impl Default for TuiModel {
    fn default() -> Self {
        TuiModel {
            selected: 0,
            message: "Enter toggles the selected service (persistent).".to_string(),
        }
    }
}

pub fn clamp_selection(model: &mut TuiModel, count: usize) {
    if count == 0 {
        model.selected = 0;
    } else if model.selected >= count {
        model.selected = count - 1;
    }
}

/// Convert a byte count to a compact 10-cell usage bar by percentage *used*.
pub fn usage_bar(percent_used: u8, cells: usize) -> String {
    let filled = ((percent_used as usize * cells) + 50) / 100;
    let filled = filled.min(cells);
    format!("[{}{}]", "#".repeat(filled), "-".repeat(cells - filled))
}

fn truncate(text: &str, max: usize) -> String {
    if text.chars().count() <= max {
        return text.to_string();
    }
    let keep = max.saturating_sub(3);
    let mut out: String = text.chars().take(keep).collect();
    out.push_str("...");
    out
}

fn clock_utc(now: u64) -> String {
    let s = fw::format_epoch(now);
    s.trim_end_matches(" UTC").to_string()
}

/// Plain-text frame (no cursor movement or colors). Unit tests and dumb
/// terminals use this; the interactive loop adds ANSI clear codes around it.
pub fn render_dashboard(s: &Status, model: &TuiModel) -> String {
    let mut lines: Vec<String> = Vec::new();
    let rule = "-".repeat(76);
    lines.push(format!(
        "MOTH // control center // v{} // {} // {}",
        VERSION,
        if s.live { "live session" } else { "installed" },
        clock_utc(s.now)
    ));
    lines.push(rule.clone());

    let mut cpu = format!(
        "{} ({})  SSE2: {}",
        s.arch,
        s.machine,
        if s.sse2 { "yes" } else { "no" }
    );
    if !s.cpu_model.is_empty() {
        cpu.push_str("  ");
        cpu.push_str(&truncate(&s.cpu_model, 42));
    }
    lines.push(format!(" Arch:  {}", cpu));

    if let Some(m) = &s.mem {
        let used = m.total_kb.saturating_sub(m.available_kb);
        lines.push(format!(
            " Mem:   {} used / {} total  {} available ({}%) {}",
            util::human_kb(used),
            util::human_kb(m.total_kb),
            util::human_kb(m.available_kb),
            m.available_percent(),
            usage_bar(m.used_percent(), 10)
        ));
        if m.swap_total_kb > 0 {
            let swap_used_pct = ((m.swap_used_kb() * 100) / m.swap_total_kb).min(100) as u8;
            lines.push(format!(
                " Swap:  {} used / {} total {}",
                util::human_kb(m.swap_used_kb()),
                util::human_kb(m.swap_total_kb),
                usage_bar(swap_used_pct, 10)
            ));
        } else {
            lines.push(" Swap:  none".to_string());
        }
    } else {
        lines.push(" Mem:   unavailable".to_string());
    }
    match &s.zram {
        Some(z) => {
            let ratio = z
                .ratio()
                .map(|r| format!("{:.1}x", r))
                .unwrap_or_else(|| "empty".to_string());
            lines.push(format!(
                " zram:  {} {} compression  {} -> {}  (saved {})",
                z.name,
                ratio,
                util::human_bytes(z.orig_bytes),
                util::human_bytes(z.compr_bytes),
                util::human_bytes(z.saved_bytes())
            ));
        }
        None => lines.push(" zram:  not active".to_string()),
    }
    let eo = if s.eo_args.is_empty() {
        "defaults".to_string()
    } else {
        s.eo_args.clone()
    };
    lines.push(format!(
        " oom:   earlyoom {} ({})",
        if s.eo_running { "running" } else { "not running" },
        eo
    ));
    let allowed = if s.fw.allowed.is_empty() {
        "none".to_string()
    } else {
        fw::format_rules(&s.fw.allowed)
    };
    lines.push(format!(
        " Firewall: {}  persistent: {}",
        if s.fw_active {
            "active, default-deny inbound"
        } else {
            "not loaded"
        },
        allowed
    ));
    if !s.fw.temp.is_empty() {
        let parts: Vec<String> = s
            .fw
            .temp
            .iter()
            .map(|t| {
                format!(
                    "{} ({} left)",
                    t.rule,
                    util::fmt_duration(t.expires.saturating_sub(s.now))
                )
            })
            .collect();
        lines.push(truncate(&format!(" Temp:  {}", parts.join(", ")), 78));
    }
    let persist = if s.persist.active {
        format!(
            "active on {}",
            s.persist.device.as_deref().unwrap_or("?")
        )
    } else {
        format!("inactive - {}", s.persist.note)
    };
    lines.push(format!(" Persist: {}", truncate(&persist, 68)));
    lines.push(rule.clone());
    lines.push(" Services (allowed through the firewall)".to_string());

    for (i, name) in fw::TUI_SERVICES.iter().enumerate() {
        let rules = fw::resolve_target(name).unwrap_or_default();
        let on = rules.iter().any(|r| s.fw.is_allowed(*r));
        let marker = if i == model.selected { ">" } else { " " };
        let ports = fw::format_rules(&rules);
        lines.push(format!(
            "{} {} [{}] {:<7} {}",
            marker,
            i + 1,
            if on { "x" } else { " " },
            name,
            ports
        ));
    }
    let ssh_status = ssh::collect_ssh_status(s.now);
    lines.push(format!(
        " sshd: {} (unit {})",
        if ssh_status.listening { "listening" } else { "not listening" },
        if ssh_status.unit_active { "active" } else { "inactive" }
    ));
    lines.push(rule);
    if !model.message.is_empty() {
        lines.push(format!(" {}", truncate(&model.message, 75)));
    } else {
        lines.push(String::new());
    }
    lines.push(" Up/Down move  Enter toggle  1-8 toggle  d drop cache  s ssh on/off".to_string());
    lines.push(" r refresh  p persistence setup  q quit".to_string());
    lines.join("\n")
}

#[cfg(unix)]
struct RawMode {
    saved: Option<String>,
    active: bool,
}

#[cfg(unix)]
impl RawMode {
    fn enter() -> RawMode {
        let saved = util::run_capture("stty", &["-g"]).ok().map(|s| s.trim().to_string());
        let ok = std::process::Command::new("stty")
            .args(["-echo", "-icanon", "min", "1", "time", "0"])
            .status()
            .map(|s| s.success())
            .unwrap_or(false);
        RawMode { saved, active: ok }
    }

    fn leave(&mut self) {
        if !self.active {
            return;
        }
        self.active = false;
        let restored = match self.saved.as_deref() {
            Some(saved) if !saved.is_empty() => std::process::Command::new("stty")
                .arg(saved)
                .status()
                .map(|s| s.success())
                .unwrap_or(false),
            _ => false,
        };
        if !restored {
            let _ = std::process::Command::new("stty").arg("sane").status();
        }
    }
}

#[cfg(unix)]
impl Drop for RawMode {
    fn drop(&mut self) {
        self.leave();
    }
}

#[cfg(target_os = "linux")]
fn stdin_ready(timeout_ms: i32) -> bool {
    #[repr(C)]
    struct PollFd {
        fd: i32,
        events: i16,
        revents: i16,
    }
    extern "C" {
        fn poll(fds: *mut PollFd, nfds: usize, timeout: i32) -> i32;
    }
    const POLLIN: i16 = 0x001;
    let mut p = PollFd {
        fd: 0,
        events: POLLIN,
        revents: 0,
    };
    unsafe { poll(&mut p, 1, timeout_ms) > 0 && (p.revents & POLLIN) != 0 }
}

#[cfg(all(unix, not(target_os = "linux")))]
fn stdin_ready(_timeout_ms: i32) -> bool {
    true
}

#[cfg(unix)]
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn read_key() -> Key {
    let mut stdin = io::stdin();
    let mut buf = [0u8; 1];
    if stdin.read(&mut buf).unwrap_or(0) == 0 {
        return Key::Quit;
    }
    if buf[0] == 0x1b && stdin_ready(40) {
        let mut seq = vec![0x1b];
        while seq.len() < 3 && stdin_ready(40) {
            let mut b = [0u8; 1];
            if stdin.read(&mut b).unwrap_or(0) == 0 {
                break;
            }
            seq.push(b[0]);
            if seq.len() == 2 && seq[1] != b'[' && seq[1] != b'O' {
                break;
            }
        }
        return parse_key_bytes(&seq);
    }
    parse_key_bytes(&buf)
}

#[cfg(not(unix))]
#[allow(dead_code)]
fn read_key() -> Key {
    Key::Quit
}

#[cfg(unix)]
fn draw(s: &Status, model: &TuiModel) {
    let frame = render_dashboard(s, model);
    let mut out = io::stdout();
    let _ = write!(out, "\x1b[H\x1b[2J{}", frame.replace('\n', "\r\n"));
    let _ = out.flush();
}

#[cfg(unix)]
fn run_persist_setup() -> Result<String, String> {
    let exe = std::env::current_exe().map_err(|e| format!("no executable path: {}", e))?;
    let status = std::process::Command::new(exe)
        .arg("persist-setup")
        .status()
        .map_err(|e| format!("could not start persist-setup: {}", e))?;
    if status.success() {
        Ok("persistence setup finished - reboot the live medium to use it.".to_string())
    } else {
        Ok(format!(
            "persistence setup exited with status {}",
            status.code().unwrap_or(-1)
        ))
    }
}

#[cfg(unix)]
fn toggle_service(s: &mut Status, model: &mut TuiModel, index: usize) {
    let Some(name) = fw::TUI_SERVICES.get(index).copied() else {
        return;
    };
    let rules = match fw::resolve_target(name) {
        Ok(r) => r,
        Err(e) => {
            model.message = e;
            return;
        }
    };
    let active = rules.iter().any(|r| s.fw.is_allowed(*r));
    let persist = Path::new(fw::PERSIST_PATH);
    let temp = Path::new(fw::TEMP_PATH);
    let now = fw::now_epoch();
    let result = if active {
        fw::remove_rules_at(persist, temp, &rules, now).and_then(|_| fw::apply_default().map(|_| ()))
    } else {
        fw::add_persistent_at(persist, &rules).and_then(|_| fw::apply_default().map(|_| ()))
    };
    match result {
        Ok(()) => {
            model.message = format!(
                "{} {} ({})",
                if active { "Blocked" } else { "Allowed" },
                name,
                fw::format_rules(&rules)
            );
            *s = status::collect_status();
        }
        Err(e) => model.message = truncate(&e, 75),
    }
}

#[cfg(unix)]
pub fn run_tui() -> i32 {
    if !util::is_root() {
        // Still useful read-only, but make it obvious why toggles fail.
    }
    let mut saved_term = RawMode::enter();
    let mut model = TuiModel::default();
    let mut s = status::collect_status();
    let _ = writeln!(io::stdout(), "\x1b[?1049h");
    let mut exit_code = 0;

    loop {
        clamp_selection(&mut model, fw::TUI_SERVICES.len());
        draw(&s, &model);
        let key = read_key();
        match key {
            Key::Quit => break,
            Key::Refresh => {
                s = status::collect_status();
                model.message = "Refreshed.".to_string();
            }
            Key::Down => {
                let n = fw::TUI_SERVICES.len();
                if n > 0 {
                    model.selected = (model.selected + 1) % n;
                }
            }
            Key::Up => {
                let n = fw::TUI_SERVICES.len();
                if n > 0 {
                    model.selected = (model.selected + n - 1) % n;
                }
            }
            Key::Enter => {
                if !util::is_root() {
                    model.message = "Run 'sudo mothctl' to change firewall services.".to_string();
                } else {
                    let idx = model.selected;
                    toggle_service(&mut s, &mut model, idx);
                }
            }
            Key::Char(c) => match c {
                '1'..='9' => {
                    let idx = (c as u8 - b'1') as usize;
                    if idx < fw::TUI_SERVICES.len() {
                        model.selected = idx;
                        if !util::is_root() {
                            model.message =
                                "Run 'sudo mothctl' to change firewall services.".to_string();
                        } else {
                            toggle_service(&mut s, &mut model, idx);
                        }
                    }
                }
                'd' | 'D' => {
                    if !util::is_root() {
                        model.message = "Run 'sudo mothctl' to drop the page cache.".to_string();
                    } else {
                        match mem::drop_page_cache(Path::new("/proc/sys/vm/drop_caches")) {
                            Ok(()) => {
                                s = status::collect_status();
                                model.message = "Clean page cache dropped (no data was lost).".to_string();
                            }
                            Err(e) => model.message = truncate(&e, 75),
                        }
                    }
                }
                's' | 'S' => {
                    if !util::is_root() {
                        model.message = "Run 'sudo mothctl' to change SSH.".to_string();
                    } else {
                        let st = ssh::collect_ssh_status(fw::now_epoch());
                        let res = if st.unit_active || st.firewall_open {
                            ssh::ssh_off(Path::new(fw::PERSIST_PATH))
                        } else {
                            ssh::ssh_on(Path::new(fw::PERSIST_PATH))
                        };
                        match res {
                            Ok(msg) => {
                                model.message = msg.lines().next().unwrap_or("").to_string();
                                s = status::collect_status();
                            }
                            Err(e) => model.message = truncate(&e, 75),
                        }
                    }
                }
                'p' | 'P' => {
                    saved_term.leave();
                    let msg = {
                        let _ = write!(io::stdout(), "\x1b[?1049l");
                        let _ = io::stdout().flush();
                        let r = run_persist_setup();
                        print!("\r\nPress Enter to return to mothctl...");
                        let _ = io::stdout().flush();
                        let mut line = String::new();
                        let _ = io::stdin().read_line(&mut line);
                        r
                    };
                    let _ = write!(io::stdout(), "\x1b[?1049h");
                    saved_term = RawMode::enter();
                    model.message = match msg {
                        Ok(m) => truncate(&m, 75),
                        Err(e) => truncate(&e, 75),
                    };
                    s = status::collect_status();
                }
                _ => {}
            },
            Key::Other => {}
        }
    }

    let _ = write!(io::stdout(), "\x1b[?1049l");
    let _ = io::stdout().flush();
    saved_term.leave();
    let _ = &mut exit_code;
    exit_code = 0;
    exit_code
}

#[cfg(not(unix))]
pub fn run_tui() -> i32 {
    println!("{}", status::render_text(&status::collect_status()));
    0
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fw::FwState;

    #[test]
    fn key_bytes_map() {
        assert_eq!(parse_key_bytes(b"q"), Key::Quit);
        assert_eq!(parse_key_bytes(b"\x03"), Key::Quit);
        assert_eq!(parse_key_bytes(b"\x1b"), Key::Quit);
        assert_eq!(parse_key_bytes(b"\r"), Key::Enter);
        assert_eq!(parse_key_bytes(b"\x1b[A"), Key::Up);
        assert_eq!(parse_key_bytes(b"\x1b[B"), Key::Down);
        assert_eq!(parse_key_bytes(b"\x1b[Z"), Key::Other);
        assert_eq!(parse_key_bytes(b"3"), Key::Char('3'));
        assert_eq!(parse_key_bytes(b"\x7f"), Key::Other);
        assert_eq!(parse_key_bytes(b""), Key::Other);
    }

    #[test]
    fn bars_scale() {
        assert_eq!(usage_bar(0, 10), "[----------]");
        assert_eq!(usage_bar(50, 10), "[#####-----]");
        assert_eq!(usage_bar(100, 10), "[##########]");
        assert_eq!(usage_bar(250, 10), "[##########]");
        assert_eq!(usage_bar(34, 10), "[###-------]");
    }

    fn sample_status() -> Status {
        let mem = mem::parse_meminfo(
            "MemTotal: 2000000 kB\nMemAvailable: 1500000 kB\nMemFree: 200000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n",
        );
        let zram = mem::ZramInfo {
            name: "zram0".into(),
            orig_bytes: 200 * 1024 * 1024,
            compr_bytes: 100 * 1024 * 1024,
            mem_used_bytes: 0,
        };
        let fwstate = FwState {
            allowed: vec![fw::parse_rule("22").unwrap()],
            temp: vec![fw::TempRule {
                id: "x".into(),
                rule: fw::parse_rule("udp/5353").unwrap(),
                expires: 1010,
            }],
        };
        Status {
            arch: "amd64".into(),
            machine: "x86_64".into(),
            sse2: true,
            cpu_model: "Intel(R) Pentium(R) M processor 1.60GHz with a very long suffix to trim".into(),
            live: true,
            persist: status::PersistState {
                live: true,
                active: false,
                device: None,
                note: "RAM only - no persistence partition found".into(),
            },
            mem,
            zram: Some(zram),
            eo_args: "-m 5 -s 5".into(),
            eo_running: true,
            fw: fwstate,
            fw_active: true,
            now: 1000,
        }
    }

    #[test]
    fn dashboard_contains_state_and_services() {
        let s = sample_status();
        let mut m = TuiModel::default();
        m.selected = 2;
        let text = render_dashboard(&s, &m);
        assert!(text.contains("MOTH // control center"));
        assert!(text.contains("live session"));
        assert!(text.contains("SSE2: yes"));
        assert!(text.contains("Mem:"));
        assert!(text.contains("zram0 2.0x compression"));
        assert!(text.contains("earlyoom running (-m 5 -s 5)"));
        assert!(text.contains("active, default-deny inbound"));
        assert!(text.contains("persistent: tcp/22"));
        assert!(text.contains("temp: udp/5353 (10s left)") || text.contains("Temp:  udp/5353 (10s left)"));
        assert!(text.contains("Persist: inactive - RAM only"));
        assert!(text.contains("> 3 [ ] http"));
        assert!(text.contains("  1 [x] ssh"));
        // Every service gets a line, numbered so number keys are discoverable.
        for (i, name) in fw::TUI_SERVICES.iter().enumerate() {
            assert!(text.contains(&format!("{} [", i + 1)), "missing {} ({})", i + 1, name);
        }
        assert!(text.lines().count() <= 34);
    }

    #[test]
    fn selection_is_clamped() {
        let mut m = TuiModel::default();
        m.selected = 99;
        clamp_selection(&mut m, fw::TUI_SERVICES.len());
        assert_eq!(m.selected, fw::TUI_SERVICES.len() - 1);
        m.selected = 1;
        clamp_selection(&mut m, 0);
        assert_eq!(m.selected, 0);
    }

    #[test]
    fn long_text_is_truncated_to_frame() {
        let s = sample_status();
        let text = render_dashboard(&s, &TuiModel::default());
        for line in text.lines() {
            assert!(line.chars().count() <= 78, "too long: {} ({})", line, line.chars().count());
        }
    }
}
