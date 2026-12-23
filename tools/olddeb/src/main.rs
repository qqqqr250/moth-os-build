//! `olddeb` - OldDeb's zero-runtime-dependency control center.
//!
//! One static binary for amd64 and i386 (no libc or shared-library needs beyond
//! the kernel) that drives the system status dashboard, the default-deny
//! firewall, low-memory actions, SSH access, live persistence setup and
//! hardware-revival presets.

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
olddeb - OldDeb control center

USAGE
  olddeb                         interactive dashboard (TUI on a terminal)
  olddeb status [--json]         system, memory, zram, firewall and persistence
  olddeb mem [show|top [N]|drop] memory details, top processes, drop page cache
  olddeb firewall <command>      manage the default-deny inbound firewall
  olddeb ssh on|off|status       reachable SSH in one step (allow 22 + sshd)
  olddeb persist-setup           make a USB/partition a live persistence medium
  olddeb preset list|info|apply  hardware-revival package presets
  olddeb version                 print version

FIREWALL
  olddeb firewall list
      Show the firewall state, persistent rules and temporary rules.
  sudo olddeb firewall allow <service|port> [--temp <duration>]
      Allow a named service (ssh, http, https, dns, mdns, samba, cups, rsync,
      vnc, rdp) or a raw port (22, tcp/22, udp/5353) through the firewall.
      Persistent by default; --temp 30m allows it only for that long.
  sudo olddeb firewall deny <service|port>
      Remove a persistent and/or temporary allow for the target.
  sudo olddeb firewall apply
      Reload /etc/olddeb/firewall.nft plus all allowed rules (the
      olddeb-firewall.service ExecStart command).

  Named services: ssh http https dns mdns samba cups rsync vnc rdp

MEMORY
  olddeb mem                  same as 'olddeb mem show'
  olddeb mem top [N]          top N processes by resident memory (default 15)
  sudo olddeb mem drop        drop clean page cache (safe; dirty pages are kept)

PERSISTENCE (live medium only)
  sudo olddeb persist-setup [--device /dev/sdX] [--yes] [--dry-run]
      Formats the chosen unused disk or partition ext4 with label 'persistence'
      and writes /persistence.conf containing '/ union'. Erases the target.
      Reboot the live medium afterwards; 'olddeb status' then shows Persistence:
      active.

PRESETS
  olddeb preset list
  olddeb preset info <name>
  sudo olddeb preset apply <name> [--dry-run]
      Install a curated package set (and enable services / allow firewall
      services) from /usr/share/olddeb/presets/*.conf.

PRIVILEGES
  Read-only commands run as any user. Commands that change firewall, memory,
  persistence, SSH or packages need root (prefix with sudo, or 'pkexec olddeb').
";

fn is_root_or_warn() -> bool {
    if util::is_root() {
        true
    } else {
        eprintln!(
            "olddeb: this command needs root privileges. Try: sudo olddeb {}",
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
                println!("usage: olddeb status [--json]");
                return 0;
            }
            other => {
                eprintln!("olddeb status: unknown option '{}'", other);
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
        "olddeb-firewall: {}",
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
        eprintln!("usage: olddeb firewall list|allow|deny|apply ...");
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
                            eprintln!("olddeb firewall allow: --temp needs a duration (e.g. 30m)");
                            return 2;
                        };
                        match util::parse_duration(v) {
                            Ok(s) => temp_secs = Some(s),
                            Err(e) => {
                                eprintln!("olddeb firewall allow: {}", e);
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
                                eprintln!("olddeb firewall allow: {}", e);
                                return 2;
                            }
                        }
                        i += 1;
                    }
                    a if a.starts_with('-') => {
                        eprintln!("olddeb firewall allow: unknown option '{}'", a);
                        return 2;
                    }
                    a => {
                        if target.is_some() {
                            eprintln!("olddeb firewall allow: only one service or port at a time");
                            return 2;
                        }
                        target = Some(a);
                        i += 1;
                    }
                }
            }
            let Some(target) = target else {
                eprintln!(
                    "usage: sudo olddeb firewall allow <service|port> [--temp <duration>]\n\
                     services: {}",
                    fw::service_names().join(" ")
                );
                return 2;
            };
            if fw::resolve_target(target).is_err() {
                eprintln!("olddeb: {}", fw::resolve_target(target).unwrap_err());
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
                    eprintln!("olddeb: {}", e);
                    1
                }
            }
        }
        "deny" | "remove" | "disallow" => {
            let Some(target) = args.get(1).map(|s| s.as_str()) else {
                eprintln!("usage: sudo olddeb firewall deny <service|port>");
                return 2;
            };
            if fw::resolve_target(target).is_err() {
                eprintln!("olddeb: {}", fw::resolve_target(target).unwrap_err());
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
                    eprintln!("olddeb: {}", e);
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
                        "olddeb-firewall: applied default-deny ruleset with {} allowed rule(s).",
                        n
                    );
                    0
                }
                Err(e) => {
                    eprintln!("olddeb: {}", e);
                    1
                }
            }
        }
        "expire" | "_expire" => {
            let Some(id) = args.get(1) else {
                eprintln!("usage: olddeb firewall expire <id>");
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
                        eprintln!("olddeb: could not reload firewall after expiry: {}", e);
                        return 1;
                    }
                    if action == "expire" {
                        println!("Expired {} temporary firewall rule(s).", n);
                    }
                    0
                }
                Err(e) => {
                    eprintln!("olddeb: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("{}", HELP);
            0
        }
        other => {
            eprintln!("olddeb firewall: unknown command '{}'", other);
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
                    println!("Most memory-hungry processes (top 5; full list: olddeb mem top):");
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
                    eprintln!("olddeb mem: /proc/meminfo is not readable");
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
                    eprintln!("olddeb: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("usage: olddeb mem [show|top [N]|drop]");
            0
        }
        other => {
            eprintln!("olddeb mem: unknown command '{}'", other);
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
            if !is_root_or_warn() {
                return 1;
            }
            match ssh::ssh_on(Path::new(fw::PERSIST_PATH)) {
                Ok(msg) => {
                    println!("{}", msg);
                    0
                }
                Err(e) => {
                    eprintln!("olddeb: {}", e);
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
                    eprintln!("olddeb: {}", e);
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
                    eprintln!("olddeb: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("usage: olddeb ssh [on|off|status|toggle]");
            0
        }
        other => {
            eprintln!("olddeb ssh: unknown action '{}' (use on, off or status)", other);
            2
        }
    }
}

fn cmd_persist(args: &[String]) -> i32 {
    let mut device: Option<String> = None;
    let mut assume_yes = false;
    let mut dry_run = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--device" | "-d" => {
                let Some(v) = args.get(i + 1) else {
                    eprintln!("olddeb persist-setup: --device needs a path such as /dev/sdb1");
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
                    "usage: sudo olddeb persist-setup [--device /dev/sdX[1]] [--yes] [--dry-run]"
                );
                return 0;
            }
            other => {
                eprintln!("olddeb persist-setup: unknown option '{}'", other);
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
            eprintln!("olddeb: {}", e);
            1
        }
    }
}

fn cmd_preset(args: &[String]) -> i32 {
    let presets = match presets::load_all() {
        Ok(p) => p,
        Err(e) => {
            eprintln!("olddeb: {}", e);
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
                eprintln!("usage: olddeb preset info <name>");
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
                    eprintln!("olddeb preset: no preset named '{}' (try: olddeb preset list)", name);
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
                        eprintln!("olddeb preset apply: unknown option '{}'", a);
                        return 2;
                    }
                    a => name = Some(a),
                }
            }
            let Some(name) = name else {
                eprintln!("usage: sudo olddeb preset apply <name> [--dry-run]");
                return 2;
            };
            let Some(p) = presets::find(&presets, name) else {
                eprintln!(
                    "olddeb preset: no preset named '{}' (try: olddeb preset list)",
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
                    eprintln!("olddeb: {}", e);
                    1
                }
            }
        }
        "-h" | "--help" | "help" => {
            println!("usage: olddeb preset list|info <name>|apply <name> [--dry-run]");
            0
        }
        other => {
            eprintln!("olddeb preset: unknown command '{}'", other);
            2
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
            "preset" | "presets" => cmd_preset(&args[1..]),
            "version" | "-V" | "--version" => {
                println!("olddeb {}", tui::VERSION);
                0
            }
            "-h" | "--help" | "help" => {
                print!("{}", HELP);
                0
            }
            "tui" | "dashboard" => tui::run_tui(),
            other => {
                eprintln!("olddeb: unknown command '{}'\n", other);
                eprint!("{}", HELP);
                2
            }
        }
    };
    std::process::exit(code);
}
