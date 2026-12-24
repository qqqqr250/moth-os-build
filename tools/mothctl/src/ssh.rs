//! `mothctl ssh on|off|status`: one step to reachable SSH on the default-deny
//! firewall. `on` allows tcp/22 persistently (idempotent) and enables/starts
//! ssh.service; `on --temp 30m` only opens tcp/22 for that long (then starts
//! ssh.service without enabling it for the next boot); `off` disables
//! ssh.service and closes tcp/22 again.

use std::path::Path;

use crate::fw;
use crate::util::{find_program, run_capture, run_passthrough};

pub const SSH_UNIT: &str = "ssh";

pub fn ssh_rule() -> fw::Rule {
    fw::parse_rule("22").expect("tcp/22 is a valid rule")
}

fn systemctl() -> std::path::PathBuf {
    find_program("systemctl", &["/usr/bin", "/bin"]).unwrap_or_else(|| "systemctl".into())
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SshStatus {
    pub unit_active: bool,
    pub unit_enabled: bool,
    pub firewall_open: bool,
    pub listening: bool,
}

pub fn parse_systemctl_is_active(stdout: &str) -> bool {
    stdout.trim() == "active"
}

pub fn parse_systemctl_is_enabled(stdout: &str) -> bool {
    stdout.trim() == "enabled"
}

/// Is any process listening on TCP port 22 according to `/proc/net/tcp` and
/// `/proc/net/tcp6` text? Used as a truthful "reachable" check.
pub fn parse_listening_port(text: &str, port: u16) -> bool {
    let want = format!(":{:04X}", port);
    for line in text.lines().skip(1) {
        let mut cols = line.split_whitespace();
        let _sl = cols.next();
        let local = match cols.next() {
            Some(v) => v,
            None => continue,
        };
        if !local.ends_with(&want) {
            continue;
        }
        // Column 4 is the socket state; 0A is LISTEN.
        let state = cols.nth(1);
        if state == Some("0A") {
            return true;
        }
    }
    false
}

/// A listening socket in `LISTEN` state on port 22 is detected whether the
/// daemon is sshd, dropbear or socket-activated.
pub fn sshd_listening(proc_root: &Path) -> bool {
    let mut found = false;
    for file in ["net/tcp", "net/tcp6"] {
        if let Ok(text) = std::fs::read_to_string(proc_root.join(file)) {
            if parse_listening_port(&text, 22) {
                found = true;
            }
        }
    }
    found
}

pub fn collect_ssh_status(now: u64) -> SshStatus {
    let sc = systemctl();
    let active = sc.to_string_lossy().to_string();
    let active_s = run_capture(&active, &["is-active", SSH_UNIT])
        .map(|s| parse_systemctl_is_active(&s))
        .unwrap_or(false);
    let enabled_s = run_capture(&active, &["is-enabled", SSH_UNIT])
        .map(|s| parse_systemctl_is_enabled(&s))
        .unwrap_or(false);
    let fw_state = fw::read_state_at(
        Path::new(fw::PERSIST_PATH),
        Path::new(fw::TEMP_PATH),
        now,
    );
    SshStatus {
        unit_active: active_s,
        unit_enabled: enabled_s,
        firewall_open: fw_state.is_allowed(ssh_rule()),
        listening: sshd_listening(Path::new("/proc")),
    }
}

pub fn render_ssh_status(s: &SshStatus) -> String {
    format!(
        "ssh service: {} ({})\nfirewall tcp/22: {}\nsshd listening: {}",
        if s.unit_active { "active" } else { "inactive" },
        if s.unit_enabled { "enabled" } else { "disabled" },
        if s.firewall_open { "allowed" } else { "closed" },
        if s.listening { "yes" } else { "no" }
    )
}

pub fn ssh_on(persist_path: &Path) -> Result<String, String> {
    // Remember what changed so the message is accurate on repeat runs.
    let already_allowed = fw::read_state_at(persist_path, Path::new(fw::TEMP_PATH), fw::now_epoch())
        .is_allowed(ssh_rule());
    if !already_allowed {
        fw::add_persistent_at(persist_path, &[ssh_rule()])?;
    }
    fw::apply_default().map_err(|e| format!("could not reload firewall: {}", e))?;

    let sc = systemctl();
    let sc = sc.to_string_lossy().to_string();
    let enable = run_passthrough(&sc, &["enable", "--now", SSH_UNIT]);
    if let Err(e) = enable {
        // Socket activation or an sshd started another way may still work;
        // report the failure instead of silently claiming success.
        return Err(format!(
            "firewall allowed tcp/22, but starting ssh.service failed: {}\n\
             Check: systemctl status ssh.service",
            e
        ));
    }
    let listening = sshd_listening(Path::new("/proc"));
    let mut msg = String::new();
    if already_allowed {
        msg.push_str("tcp/22 was already allowed; ssh.service enabled and started.\n");
    } else {
        msg.push_str("Allowed tcp/22 persistently and started ssh.service.\n");
    }
    msg.push_str(if listening {
        "sshd is listening on port 22."
    } else {
        "sshd is starting (port 22 not open yet)."
    });
    msg.push_str(&format!(
        "\nConnect from another machine: ssh {}@<this-ip>\nCheck with: mothctl ssh status   Disable with: sudo mothctl ssh off",
        whoami()
    ));
    Ok(msg)
}

/// Open tcp/22 temporarily for `secs` seconds and start ssh.service without
/// enabling it. The temporary rule is removed (and the firewall reloaded) by
/// the scheduled `mothctl firewall _expire` helper.
pub fn ssh_on_temp(temp_path: &Path, secs: u64) -> Result<String, String> {
    if secs == 0 {
        return Err("temporary SSH needs a positive duration".to_string());
    }
    let now = fw::now_epoch();
    let id = format!("ssh{:x}{:x}", now, std::process::id());
    let expires = fw::add_temp_at(temp_path, &[ssh_rule()], secs, now, &id)?;
    fw::apply_default().map_err(|e| format!("could not reload firewall: {}", e))?;
    fw::schedule_expiry(&id, secs)?;

    let sc = systemctl();
    let sc = sc.to_string_lossy().to_string();
    run_passthrough(&sc, &["start", SSH_UNIT]).map_err(|e| {
        format!(
            "firewall allowed tcp/22 temporarily, but starting ssh.service failed: {}\n\
             Check: systemctl status ssh.service",
            e
        )
    })?;
    let listening = sshd_listening(Path::new("/proc"));
    let mut msg = format!(
        "Allowed tcp/22 temporarily for {} (expires at {}).\n",
        crate::util::fmt_duration(secs),
        fw::format_epoch(expires)
    );
    msg.push_str(if listening {
        "sshd is listening on port 22; the firewall closes it again when the timer expires.\n"
    } else {
        "sshd is starting (port 22 not open yet); the firewall closes it again when the timer expires.\n"
    });
    msg.push_str(&format!(
        "Connect from another machine: ssh {}@<this-ip>\nClose now with: sudo mothctl ssh off",
        whoami()
    ));
    Ok(msg)
}

pub fn ssh_off(persist_path: &Path) -> Result<String, String> {
    let sc = systemctl();
    let sc = sc.to_string_lossy().to_string();
    // Disable the unit first so a crash still leaves SSH off after reboot.
    let _ = run_passthrough(&sc, &["disable", "--now", SSH_UNIT]);
    let rules = [ssh_rule()];
    let removed = fw::remove_rules_at(
        persist_path,
        Path::new(fw::TEMP_PATH),
        &rules,
        fw::now_epoch(),
    )?;
    fw::apply_default().map_err(|e| format!("could not reload firewall: {}", e))?;
    if removed > 0 {
        Ok("Stopped ssh.service and closed tcp/22.".to_string())
    } else {
        Ok("Stopped ssh.service; tcp/22 was already closed.".to_string())
    }
}

pub fn whoami() -> String {
    std::env::var("SUDO_USER")
        .or_else(|_| std::env::var("USER"))
        .unwrap_or_else(|_| "user".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn systemctl_output_parsing() {
        assert!(parse_systemctl_is_active("active\n"));
        assert!(!parse_systemctl_is_active("inactive\n"));
        assert!(parse_systemctl_is_enabled("enabled\n"));
        assert!(!parse_systemctl_is_enabled("disabled\n"));
        assert!(!parse_systemctl_is_enabled("static\n"));
    }

    #[test]
    fn proc_net_tcp_detects_listen_22() {
        let header = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n";
        let listen = "   0: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1 1 0 100 0 0 10 0\n";
        let established = "   1: 00000000:0016 0100007F:C350 01 00000000:00000000 00:00000000 00000000     0        0 2 1 0 20 0 0 10 0\n";
        assert!(parse_listening_port(&format!("{}{}", header, listen), 22));
        assert!(!parse_listening_port(&format!("{}{}", header, established), 22));
        assert!(!parse_listening_port(&format!("{}{}", header, listen), 2222));
        assert!(parse_listening_port(header, 22) == false);
    }

    #[test]
    fn proc_roots_detect_listening() {
        let root = std::env::temp_dir().join(format!("moth-ssh-{}", std::process::id()));
        let net = root.join("net");
        std::fs::create_dir_all(&net).unwrap();
        std::fs::write(net.join("tcp"), "sl local\n 0: 00000000:0016 00000000:0000 0A x\n").unwrap();
        assert!(sshd_listening(&root));
        std::fs::write(net.join("tcp"), "sl local\n").unwrap();
        assert!(!sshd_listening(&root));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn status_rendering_mentions_each_part() {
        let s = SshStatus {
            unit_active: true,
            unit_enabled: true,
            firewall_open: false,
            listening: true,
        };
        let text = render_ssh_status(&s);
        assert!(text.contains("ssh service: active (enabled)"));
        assert!(text.contains("firewall tcp/22: closed"));
        assert!(text.contains("sshd listening: yes"));
    }
}
