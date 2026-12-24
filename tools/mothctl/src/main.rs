//! `mothctl` - MOTH OS's zero-runtime-dependency control center.
//!
//! One static binary for amd64 and i386 (no libc or shared-library needs beyond
//! the kernel) that drives the system status dashboard, the default-deny
//! firewall, low-memory actions, SSH access, live persistence setup and
//! hardware-revival presets.

mod dim;
mod fw;
mod mem;
mod persist;
mod presets;
mod ssh;
mod status;
mod tui;
mod util;

use std::path::Path;

const HELP: &str = "\
mothctl - MOTH OS control center

USAGE
  mothctl                         interactive dashboard (TUI on a terminal)
  mothctl status [--json]         system, memory, zram, firewall and persistence
  mothctl mem [show|top [N]|drop] memory details, top processes, drop page cache
  mothctl firewall <command>      manage the default-deny inbound firewall
  mothctl ssh on|off|status       reachable SSH in one step (allow 22 + sshd)
  mothctl cocoon [init]           grow a persistent USB/partition (live persistence)
  mothctl persist-setup           same as 'mothctl cocoon'
  mothctl preset list|info|apply  hardware-revival package presets
  mothctl lamp                    apply the 'lan' preset (home LAN node)
  mothctl dim on|off|toggle       low-glare Dim / Low-Power mode (no root needed)
  mothctl version                 print version

DIM / LOW-POWER MODE
  mothctl dim [on|off|toggle|status]
      Toggle the per-user low-glare preset shared with the deshell panel.
      The flag lives in ~/.config/moth/dim; no root is needed.

FIREWALL
  mothctl firewall list
      Show the firewall state, persistent rules and temporary rules.
  sudo mothctl firewall allow <service|port> [--temp <duration>]
      Allow a named service (ssh, http, https, dns, mdns, samba, cups, rsync,
      vnc, rdp) or a raw port (22, tcp/22, udp/5353) through the firewall.
      Persistent by default; --temp 30m allows it only for that long.
  sudo mothctl firewall deny <service|port>
      Remove a persistent and/or temporary allow for the target.
  sudo mothctl firewall apply
      Reload /etc/moth/firewall.nft plus all allowed rules (the
      moth-firewall.service ExecStart command).

  Named services: ssh http https dns mdns samba cups rsync vnc rdp

MEMORY
  mothctl mem                  same as 'mothctl mem show'
  mothctl mem top [N]          top N processes by resident memory (default 15)
  sudo mothctl mem drop        drop clean page cache (safe; dirty pages are kept)

PERSISTENCE (live medium only)
  sudo mothctl cocoon [init] [--device /dev/sdX] [--yes] [--dry-run]
  sudo mothctl persist-setup [--device /dev/sdX] [--yes] [--dry-run]
      Wraps the live medium in a persistence partition: formats the chosen
      unused disk or partition ext4 with label 'persistence' and writes
      /persistence.conf containing '/ union'. Erases the target. ('cocoon'
      and 'persist-setup' are the same growth step; 'init' is accepted.)
      Reboot the live medium afterwards; 'mothctl status' then shows
      Persistence: active.

PRESETS
  mothctl preset list
  mothctl preset info <name>
  sudo mothctl preset apply <name> [--dry-run]
      Install a curated package set (and enable services / allow firewall
      services) from /usr/share/moth/presets/*.conf.
  sudo mothctl lamp [--dry-run]
      Apply the 'lan' preset: home LAN node with SSH, Samba, CUPS and mDNS.

SSH
  sudo mothctl ssh on [--temp 30m]
      Allow tcp/22 and start ssh.service. With --temp the firewall only
      opens for that long (the palette shortcut '>ssh 30m' uses this).
  sudo mothctl ssh off
      Disable ssh.service and close tcp/22 (persistent and temporary rules).

PRIVILEGES
  Read-only commands run as any user. Commands that change firewall, memory,
  persistence, SSH or packages need root (prefix with sudo, or 'pkexec mothctl').
";

fn is_root_or_warn() -> bool {
    if util::is_root() {
        true
    } else {
        eprintln!(
            "mothctl: this command needs root privileges. Try: sudo mothctl {}",
            std::env::args().skip(1).collect::<Vec<_>>().join(" ")
        );
        false
    }
}

fn cmd_status(args: &[String]) -> i32 {
    let mut json = false;
    for a in args {
        match a.as_str() {
            "--json" | "-j" => json = true,
            "-h" | "--help" => {
                println!("usage: mothctl status [--json]");
                return 0;
            }
            other => {
                eprintln!("mothctl status: unknown option '{}'", other);
                return 2;
            }
        }
    }
    let s = status::collect_status();
    if json {
        println!("{}", status::render_json(&s));
    } else {
        println!("{}", status::render_text(&s));
    }
    0
}

fn firewall_list() -> i32 {
    let now = fw::now_epoch();
    let state = fw::read_state_at(Path::new(fw::PERSIST_PATH), Path::new(fw::TEMP_PATH), now);
    println!(
        "moth-firewall: {}",
        if fw::firewall_active() {
            "active, default-deny inbound"
        } else {
            "not loaded (or inactive)"
        }
    );
    println!("base ruleset: {}", fw::BASE_PATH);
    if state.allowed.is_empty() {
        println!("persistent allow rules: none");
    } else {
        println!("persistent allow rules:");
        for r in &state.allowed {
            println!("  {} ({}:{})", r, r.proto.as_str(), r.port);
        }
    }
    if state.temp.is_empty() {
        println!("temporary allow rules: none");
    } else {
        println!("temporary allow rules:");
        for t in &state.temp {
            let left = t.expires.saturating_sub(now);
            println!(
                "  {} (expires in {}, at {})",
                t.rule,
                util::fmt_duration(left),
                fw::format_epoch(t.expires)
            );
        }
    }
    println!("Named services: {}", fw::service_names().join(" "));
    0
}

fn cmd_firewall(args: &[String]) -> i32 {
    let Some(action) = args.first().map(|s| s.as_str()) else {
        eprintln!("usage: mothctl firewall list|allow|deny|apply ...");
        return 2;
    };
    match action {
        "list" | "status" | "show" => firewall_list(),
        "allow" => {
            let mut target: Option<&str> = None;
            let mut temp_secs: Option<u64> = None;
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "--temp" | "-t" => {
                        let Some(v) = args.get(i + 1) else {
                            eprintln!("mothctl firewall allow: --temp needs a duration (e.g. 30m)");
                            return 2;
                        };
                        match util::parse_duration(v) {
                            Ok(s) => temp_secs = Some(s),
                            Err(e) => {
                                eprintln!("mothctl firewall allow: {}", e);
                                return 2;
                            }
                        }
                        i += 2;
                    }
                    a if a.starts_with("--temp=") => {
                        let v = &a["--temp=".len()..];
                        match util::parse_duration(v) {
                            Ok(s) => temp_secs = Some(s),
                            Err(e) => {
                                eprintln!("mothctl firewall allow: {}", e);
                                return 2;
                            }
                        }
                        i += 1;
                    }
                    a if a.starts_with('-') => {
                        eprintln!("mothctl firewall allow: unknown option '{}'", a);
                        return 2;
                    }
                    a => {
                        if target.is_some() {
                            eprintln!("mothctl firewall allow: only one service or port at a time");
                            return 2;
                        }
                        target = Some(a);
                        i += 1;
                    }
                }
            }
            let Some(target) = target else {
                eprintln!(
                    "usage: sudo mothctl firewall allow <service|port> [--temp <duration>]\n\
                     services: {}",
                    fw::service_names().join(" ")
                );
                return 2;
            };
            if fw::resolve_target(target).is_err() {
                eprintln!("mothctl: {}", fw::resolve_target(target).unwrap_err());
                return 2;
            }
            if !is_root_or_warn() {
                return 1;
            }
            match fw::cli_allow(
                target,
                temp_secs,
                fw::now_epoch(),
                Path::new(fw::PERSIST_PATH),
                Path::new(fw::TEMP_PATH),
            ) {
                Ok(msg) => {
                    println!("{}", msg);
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "deny" | "remove" | "disallow" => {
            let Some(target) = args.get(1).map(|s| s.as_str()) else {
                eprintln!("usage: sudo mothctl firewall deny <service|port>");
                return 2;
            };
            if fw::resolve_target(target).is_err() {
                eprintln!("mothctl: {}", fw::resolve_target(target).unwrap_err());
                return 2;
            }
            if !is_root_or_warn() {
                return 1;
            }
            match fw::cli_deny(
                target,
                fw::now_epoch(),
                Path::new(fw::PERSIST_PATH),
                Path::new(fw::TEMP_PATH),
            ) {
                Ok(msg) => {
                    println!("{}", msg);
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "apply" => {
            if !is_root_or_warn() {
                return 1;
            }
            match fw::apply_default() {
                Ok(n) => {
                    println!(
                        "moth-firewall: applied default-deny ruleset with {} allowed rule(s).",
                        n
                    );
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "expire" | "_expire" => {
            let Some(id) = args.get(1) else {
                eprintln!("usage: mothctl firewall expire <id>");
                return 2;
            };
            let mut sleep_for: Option<u64> = None;
            let mut i = 2;
            while i < args.len() {
                if args[i] == "--sleep" {
                    sleep_for = args.get(i + 1).and_then(|v| v.parse::<u64>().ok());
                    i += 2;
                } else {
                    i += 1;
                }
            }
            if let Some(secs) = sleep_for {
                fw::sleep_secs(secs);
            }
            let now = fw::now_epoch();
            match fw::expire_id_at(Path::new(fw::TEMP_PATH), id, now) {
                Ok(n) => {
                    if let Err(e) = fw::apply_default() {
                        eprintln!("mothctl: could not reload firewall after expiry: {}", e);
                        return 1;
                    }
                    if action == "expire" {
                        println!("Expired {} temporary firewall rule(s).", n);
                    }
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("{}", HELP);
            0
        }
        other => {
            eprintln!("mothctl firewall: unknown command '{}'", other);
            eprintln!("commands: list, allow, deny, apply, expire");
            2
        }
    }
}

fn cmd_mem(args: &[String]) -> i32 {
    let action = args.first().map(|s| s.as_str()).unwrap_or("show");
    match action {
        "show" | "status" => {
            match mem::collect_meminfo() {
                Some(m) => {
                    let zram = mem::read_zram(Path::new("/sys/block"));
                    let eo_args = mem::collect_earlyoom_args();
                    let eo_running = mem::earlyoom_running(Path::new("/proc"));
                    let lines = mem::memory_detail_lines(&m, zram.as_ref(), &eo_args, eo_running);
                    println!("Memory");
                    for line in &lines {
                        println!("  {}", line);
                    }
                    println!();
                    println!("Most memory-hungry processes (top 5; full list: mothctl mem top):");
                    let top = mem::top_processes(Path::new("/proc"), 5);
                    if top.is_empty() {
                        println!("  (none visible)");
                    }
                    for p in top {
                        println!(
                            "  {:>7}  {:>9}  {}",
                            p.pid,
                            util::human_kb(p.rss_kb),
                            p.name
                        );
                    }
                    0
                }
                None => {
                    eprintln!("mothctl mem: /proc/meminfo is not readable");
                    1
                }
            }
        }
        "top" => {
            let limit = args
                .get(1)
                .and_then(|v| v.parse::<usize>().ok())
                .filter(|n| *n > 0)
                .unwrap_or(15);
            let top = mem::top_processes(Path::new("/proc"), limit);
            println!("{:>7}  {:>9}  {}", "PID", "RSS", "COMMAND");
            for p in top {
                println!(
                    "{:>7}  {:>9}  {}",
                    p.pid,
                    util::human_kb(p.rss_kb),
                    p.name
                );
            }
            0
        }
        "drop" => {
            if !is_root_or_warn() {
                return 1;
            }
            match mem::drop_page_cache(Path::new("/proc/sys/vm/drop_caches")) {
                Ok(()) => {
                    println!("Dropped clean page cache (dirty pages and data are unaffected).");
                    if let Some(m) = mem::collect_meminfo() {
                        println!(
                            "Memory now: {} available of {} ({}%)",
                            util::human_kb(m.available_kb),
                            util::human_kb(m.total_kb),
                            m.available_percent()
                        );
                    }
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("usage: mothctl mem [show|top [N]|drop]");
            0
        }
        other => {
            eprintln!("mothctl mem: unknown command '{}'", other);
            2
        }
    }
}

fn cmd_ssh(args: &[String]) -> i32 {
    match args.first().map(|s| s.as_str()).unwrap_or("status") {
        "status" | "show" => {
            let s = ssh::collect_ssh_status(fw::now_epoch());
            println!("{}", ssh::render_ssh_status(&s));
            if s.unit_active && s.firewall_open && s.listening {
                0
            } else {
                3
            }
        }
        "on" | "enable" => {
            let mut temp_secs: Option<u64> = None;
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "-h" | "--help" => {
                        println!("usage: sudo mothctl ssh on [--temp <duration>]");
                        println!("       sudo mothctl ssh off|status|toggle");
                        return 0;
                    }
                    "--temp" | "-t" => {
                        let Some(v) = args.get(i + 1) else {
                            eprintln!("mothctl ssh on: --temp needs a duration (e.g. 30m)");
                            return 2;
                        };
                        match util::parse_duration(v) {
                            Ok(s) => temp_secs = Some(s),
                            Err(e) => {
                                eprintln!("mothctl ssh on: {}", e);
                                return 2;
                            }
                        }
                        i += 2;
                    }
                    a if a.starts_with("--temp=") => {
                        let v = &a["--temp=".len()..];
                        match util::parse_duration(v) {
                            Ok(s) => temp_secs = Some(s),
                            Err(e) => {
                                eprintln!("mothctl ssh on: {}", e);
                                return 2;
                            }
                        }
                        i += 1;
                    }
                    a if a.starts_with('-') => {
                        eprintln!("mothctl ssh on: unknown option '{}'", a);
                        return 2;
                    }
                    a => {
                        // A bare duration is shorthand for --temp.
                        match util::parse_duration(a) {
                            Ok(s) => temp_secs = Some(s),
                            Err(e) => {
                                eprintln!("mothctl ssh on: {}", e);
                                return 2;
                            }
                        }
                        i += 1;
                    }
                }
            }
            if !is_root_or_warn() {
                return 1;
            }
            let res = match temp_secs {
                Some(secs) => ssh::ssh_on_temp(Path::new(fw::TEMP_PATH), secs),
                None => ssh::ssh_on(Path::new(fw::PERSIST_PATH)),
            };
            match res {
                Ok(msg) => {
                    println!("{}", msg);
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "off" | "disable" => {
            if !is_root_or_warn() {
                return 1;
            }
            match ssh::ssh_off(Path::new(fw::PERSIST_PATH)) {
                Ok(msg) => {
                    println!("{}", msg);
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "toggle" => {
            if !is_root_or_warn() {
                return 1;
            }
            let st = ssh::collect_ssh_status(fw::now_epoch());
            let res = if st.unit_active || st.firewall_open {
                ssh::ssh_off(Path::new(fw::PERSIST_PATH))
            } else {
                ssh::ssh_on(Path::new(fw::PERSIST_PATH))
            };
            match res {
                Ok(msg) => {
                    println!("{}", msg);
                    0
                }
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!(
                "usage: mothctl ssh [on [--temp <duration>]|off|status|toggle]"
            );
            0
        }
        other => {
            eprintln!("mothctl ssh: unknown action '{}' (use on, off or status)", other);
            2
        }
    }
}

fn cmd_persist(args: &[String]) -> i32 {
    cmd_persist_named(args, "persist-setup")
}

fn cmd_persist_named(args: &[String], name: &str) -> i32 {
    let mut device: Option<String> = None;
    let mut assume_yes = false;
    let mut dry_run = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--device" | "-d" => {
                let Some(v) = args.get(i + 1) else {
                    eprintln!("mothctl {}: --device needs a path such as /dev/sdb1", name);
                    return 2;
                };
                device = Some(v.clone());
                i += 2;
            }
            a if a.starts_with("--device=") => {
                device = Some(a["--device=".len()..].to_string());
                i += 1;
            }
            "--yes" | "-y" => {
                assume_yes = true;
                i += 1;
            }
            "--dry-run" | "-n" => {
                dry_run = true;
                i += 1;
            }
            "-h" | "--help" => {
                println!(
                    "usage: sudo mothctl {} [--device /dev/sdX[1]] [--yes] [--dry-run]",
                    name
                );
                return 0;
            }
            other => {
                eprintln!("mothctl {}: unknown option '{}'", name, other);
                return 2;
            }
        }
    }
    if !dry_run && !is_root_or_warn() {
        return 1;
    }
    match persist::run_setup(device.as_deref(), assume_yes, dry_run) {
        Ok(()) => 0,
        Err(e) => {
            eprintln!("mothctl: {}", e);
            1
        }
    }
}

fn cmd_preset(args: &[String]) -> i32 {
    let presets = match presets::load_all() {
        Ok(p) => p,
        Err(e) => {
            eprintln!("mothctl: {}", e);
            return 1;
        }
    };
    match args.first().map(|s| s.as_str()).unwrap_or("list") {
        "list" | "ls" => {
            print!("{}", presets::render_list(&presets));
            0
        }
        "info" | "show" => {
            let Some(name) = args.get(1) else {
                eprintln!("usage: mothctl preset info <name>");
                return 2;
            };
            match presets::find(&presets, name) {
                Some(p) => {
                    print!("{}", presets::render_info(p));
                    println!("\nThis is what apply would do:");
                    print!("{}", presets::describe_plan(p));
                    0
                }
                None => {
                    eprintln!("mothctl preset: no preset named '{}' (try: mothctl preset list)", name);
                    1
                }
            }
        }
        "apply" => {
            let mut name: Option<&str> = None;
            let mut dry_run = false;
            for a in &args[1..] {
                match a.as_str() {
                    "--dry-run" | "-n" => dry_run = true,
                    a if a.starts_with('-') => {
                        eprintln!("mothctl preset apply: unknown option '{}'", a);
                        return 2;
                    }
                    a => name = Some(a),
                }
            }
            let Some(name) = name else {
                eprintln!("usage: sudo mothctl preset apply <name> [--dry-run]");
                return 2;
            };
            let Some(p) = presets::find(&presets, name) else {
                eprintln!(
                    "mothctl preset: no preset named '{}' (try: mothctl preset list)",
                    name
                );
                return 1;
            };
            if !dry_run && !is_root_or_warn() {
                return 1;
            }
            match presets::apply_preset(p, dry_run) {
                Ok(()) => 0,
                Err(e) => {
                    eprintln!("mothctl: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("usage: mothctl preset list|info <name>|apply <name> [--dry-run]");
            0
        }
        other => {
            eprintln!("mothctl preset: unknown command '{}'", other);
            2
        }
    }
}

fn cmd_cocoon(args: &[String]) -> i32 {
    let rest = match args.first().map(|s| s.as_str()) {
        Some("init") | Some("setup") => &args[1..],
        Some("-h") | Some("--help") | Some("help") => {
            println!(
                "usage: sudo mothctl cocoon [init] [--device /dev/sdX[1]] [--yes] [--dry-run]"
            );
            println!("Wraps the live medium in a persistent partition (same as persist-setup).");
            return 0;
        }
        _ => args,
    };
    cmd_persist_named(rest, "cocoon")
}

fn cmd_lamp(args: &[String]) -> i32 {
    let mut dry_run = false;
    for a in args {
        match a.as_str() {
            "--dry-run" | "-n" => dry_run = true,
            "-h" | "--help" | "help" => {
                println!("usage: sudo mothctl lamp [--dry-run]");
                println!("Applies the 'lan' preset: home LAN node with SSH, files and printer.");
                return 0;
            }
            other => {
                eprintln!("mothctl lamp: unknown option '{}'", other);
                return 2;
            }
        }
    }
    let presets = match presets::load_all() {
        Ok(p) => p,
        Err(e) => {
            eprintln!("mothctl: {}", e);
            return 1;
        }
    };
    let Some(p) = presets::find(&presets, "lan") else {
        eprintln!(
            "mothctl lamp: the 'lan' preset is not installed (expected {}/lan.conf)",
            presets::PRESET_DIR
        );
        return 1;
    };
    if !dry_run && !is_root_or_warn() {
        return 1;
    }
    match presets::apply_preset(p, dry_run) {
        Ok(()) => 0,
        Err(e) => {
            eprintln!("mothctl: {}", e);
            1
        }
    }
}

fn cmd_dim(args: &[String]) -> i32 {
    let action = args.first().map(|s| s.as_str()).unwrap_or("status");
    match action {
        "-h" | "--help" | "help" => {
            println!("usage: mothctl dim [on|off|toggle|status]");
            return 0;
        }
        _ => {}
    }
    let path = dim::dim_path();
    match dim::run_at(&path, action) {
        Ok(on) => {
            println!("{}", dim::status_line(on, action));
            0
        }
        Err(e) => {
            eprintln!("mothctl: {}", e);
            1
        }
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let code = if args.is_empty() {
        if util::is_tty(1) && util::is_tty(0) {
            tui::run_tui()
        } else {
            cmd_status(&[])
        }
    } else {
        match args[0].as_str() {
            "status" | "st" => cmd_status(&args[1..]),
            "firewall" | "fw" => cmd_firewall(&args[1..]),
            "mem" | "memory" => cmd_mem(&args[1..]),
            "ssh" => cmd_ssh(&args[1..]),
            "persist-setup" | "persist" => cmd_persist(&args[1..]),
            "cocoon" => cmd_cocoon(&args[1..]),
            "preset" | "presets" => cmd_preset(&args[1..]),
            "lamp" => cmd_lamp(&args[1..]),
            "dim" => cmd_dim(&args[1..]),
            "version" | "-V" | "--version" => {
                println!("mothctl {}", tui::VERSION);
                0
            }
            "-h" | "--help" | "help" => {
                print!("{}", HELP);
                0
            }
            "tui" | "dashboard" => tui::run_tui(),
            other => {
                eprintln!("mothctl: unknown command '{}'\n", other);
                eprint!("{}", HELP);
                2
            }
        }
    };
    std::process::exit(code);
}
