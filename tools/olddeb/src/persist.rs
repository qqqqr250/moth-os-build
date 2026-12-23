//! `olddeb persist-setup`: prepare a USB stick or spare partition as a
//! live-boot persistence medium (ext4 labelled `persistence` with
//! `/persistence.conf` containing `/ union`).
//!
//! Device discovery reads `/sys/block` and `/proc/mounts` directly, so no
//! external tool is needed to decide what is safe to offer. Writing uses the
//! standard parted/e2fsprogs/util-linux commands that OldDeb already ships.

use std::fs;
use std::io::{self, Write};
use std::path::Path;
use std::time::{Duration, Instant};

use crate::util::human_bytes;

const SYS_BLOCK: &str = "/sys/block";
const DEV_ROOT: &str = "/dev";
const PERSISTENCE_CONF: &str = "/ union\n";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BlockDevice {
    pub name: String,
    pub path: String,
    pub size_bytes: u64,
    pub is_disk: bool,
    pub removable: bool,
    pub model: String,
    pub parent: Option<String>,
    pub mounts: Vec<String>,
}

impl BlockDevice {
    pub fn kind(&self) -> &'static str {
        if self.is_disk {
            if self.removable {
                "usb/removable disk"
            } else {
                "disk"
            }
        } else {
            "partition"
        }
    }
}

fn read_trim(path: &Path) -> Option<String> {
    fs::read_to_string(path).ok().map(|s| s.trim().to_string())
}

fn disk_name_skipped(name: &str) -> bool {
    const SKIP: &[&str] = &["loop", "ram", "zram", "fd", "sr", "dm-", "md", "nbd", "mtdblock"];
    SKIP.iter().any(|p| name.starts_with(p))
}

/// Parse `/proc/mounts`-style text into `(source, target)` pairs.
pub fn parse_mount_pairs(mounts: &str) -> Vec<(String, String)> {
    let mut out = Vec::new();
    for line in mounts.lines() {
        let mut parts = line.split_whitespace();
        if let (Some(src), Some(tgt)) = (parts.next(), parts.next()) {
            out.push((src.to_string(), tgt.to_string()));
        }
    }
    out
}

/// Enumerate whole disks and partitions from a `/sys/block` tree.
pub fn scan_devices(
    sys_block: &Path,
    dev_root: &Path,
    mounts: &[(String, String)],
) -> Vec<BlockDevice> {
    let mut disks: Vec<BlockDevice> = Vec::new();
    let entries = match fs::read_dir(sys_block) {
        Ok(e) => e,
        Err(_) => return disks,
    };
    let mut names: Vec<String> = entries
        .flatten()
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| !disk_name_skipped(n))
        .collect();
    names.sort();

    for name in names {
        let dir = sys_block.join(&name);
        if !dir.is_dir() {
            continue;
        }
        let sectors: u64 = match read_trim(&dir.join("size")).and_then(|s| s.parse().ok()) {
            Some(v) if v > 0 => v,
            _ => continue,
        };
        let dev_path = dev_root.join(&name);
        if !dev_path.exists() {
            continue;
        }
        let removable = read_trim(&dir.join("removable")).as_deref() == Some("1");
        let model = read_trim(&dir.join("device/model"))
            .or_else(|| read_trim(&dir.join("device/name")))
            .unwrap_or_default();
        let path = dev_path.to_string_lossy().to_string();
        let disk_mounts: Vec<String> = mounts
            .iter()
            .filter(|(src, _)| src == &path)
            .map(|(_, tgt)| tgt.clone())
            .collect();
        disks.push(BlockDevice {
            name: name.clone(),
            path: path.clone(),
            size_bytes: sectors.saturating_mul(512),
            is_disk: true,
            removable,
            model: model.clone(),
            parent: None,
            mounts: disk_mounts,
        });

        // Partitions are subdirectories of the disk directory carrying a
        // `partition` file (e.g. /sys/block/sdb/sdb1/partition).
        let mut parts: Vec<String> = fs::read_dir(&dir)
            .map(|rd| {
                rd.flatten()
                    .filter_map(|e| e.file_name().into_string().ok())
                    .filter(|n| n != &name && dir.join(n).join("partition").is_file())
                    .collect()
            })
            .unwrap_or_default();
        parts.sort();
        for part in parts {
            let pdir = dir.join(&part);
            let psectors: u64 = match read_trim(&pdir.join("size")).and_then(|s| s.parse().ok()) {
                Some(v) if v > 0 => v,
                _ => continue,
            };
            let ppath = dev_root.join(&part);
            if !ppath.exists() {
                continue;
            }
            let ppath_s = ppath.to_string_lossy().to_string();
            let pmounts: Vec<String> = mounts
                .iter()
                .filter(|(src, _)| src == &ppath_s)
                .map(|(_, tgt)| tgt.clone())
                .collect();
            disks.push(BlockDevice {
                name: part,
                path: ppath_s,
                size_bytes: psectors.saturating_mul(512),
                is_disk: false,
                removable,
                model: model.clone(),
                parent: Some(name.clone()),
                mounts: pmounts,
            });
        }
    }
    disks.sort_by(|a, b| a.path.cmp(&b.path));
    disks
}

/// Devices that are not mounted and whose disk has no mounted partition, so
/// reformatting them cannot touch the running live medium or installed root.
pub fn candidates(devices: &[BlockDevice]) -> Vec<BlockDevice> {
    let busy_disks: Vec<&str> = devices
        .iter()
        .filter(|d| !d.mounts.is_empty())
        .map(|d| {
            if let Some(parent) = &d.parent {
                parent.as_str()
            } else {
                d.name.as_str()
            }
        })
        .collect();
    let mut out: Vec<BlockDevice> = Vec::new();
    for d in devices {
        if !d.mounts.is_empty() {
            continue;
        }
        let disk = d.parent.as_deref().unwrap_or(d.name.as_str());
        if busy_disks.contains(&disk) {
            continue;
        }
        out.push(d.clone());
    }
    out
}

/// `/dev/sdb` -> `/dev/sdb1`, `/dev/nvme0n1` -> `/dev/nvme0n1p1`.
pub fn part1_path(dev: &str) -> String {
    let base = dev.trim_end_matches('/');
    let last = base.rsplit('/').next().unwrap_or(base);
    if last.chars().last().map(|c| c.is_ascii_digit()).unwrap_or(false) {
        format!("{}p1", base)
    } else {
        format!("{}1", base)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Step {
    Run { prog: String, args: Vec<String> },
    WaitFor { path: String, secs: u64 },
    WriteConf { dir: String },
    Sync,
    RemoveDir { dir: String },
}

impl Step {
    pub fn describe(&self) -> String {
        match self {
            Step::Run { prog, args } => {
                let mut s = prog.clone();
                for a in args {
                    s.push(' ');
                    s.push_str(a);
                }
                s
            }
            Step::WaitFor { path, secs } => format!("wait up to {}s for {}", secs, path),
            Step::WriteConf { dir } => format!("write {}/persistence.conf: / union", dir),
            Step::Sync => "sync".to_string(),
            Step::RemoveDir { dir } => format!("rmdir {}", dir),
        }
    }
}

fn cmd(prog: &str, args: &[&str]) -> Step {
    Step::Run {
        prog: prog.to_string(),
        args: args.iter().map(|s| s.to_string()).collect(),
    }
}

/// Full sequence for reformatting a whole disk as a persistence medium.
pub fn whole_disk_plan(dev: &str, size_bytes: u64, mount_dir: &str) -> Vec<Step> {
    // msdos labels cannot describe a partition starting at 1MiB and ending
    // past 2 TiB, so fall back to GPT for very large disks.
    let label = if size_bytes > 2 * 1024 * 1024 * 1024 * 1024 - 1024 * 1024 {
        "gpt"
    } else {
        "msdos"
    };
    let part = part1_path(dev);
    vec![
        cmd("wipefs", &["-a", dev]),
        cmd(
            "parted",
            &[
                "--script",
                "--align",
                "optimal",
                dev,
                "mklabel",
                label,
                "mkpart",
                "primary",
                "ext4",
                "1MiB",
                "100%",
            ],
        ),
        cmd("partprobe", &[dev]),
        cmd("udevadm", &["settle", "--timeout=5"]),
        Step::WaitFor {
            path: part.clone(),
            secs: 8,
        },
        cmd("mkfs.ext4", &["-F", "-L", "persistence", &part]),
        cmd("mount", &[&part, mount_dir]),
        Step::WriteConf {
            dir: mount_dir.to_string(),
        },
        Step::Sync,
        cmd("umount", &[mount_dir]),
        Step::RemoveDir {
            dir: mount_dir.to_string(),
        },
    ]
}

/// Sequence for formatting an existing partition (keeps the partition table).
pub fn partition_plan(dev: &str, mount_dir: &str) -> Vec<Step> {
    vec![
        cmd("wipefs", &["-a", dev]),
        cmd("mkfs.ext4", &["-F", "-L", "persistence", dev]),
        cmd("mount", &[dev, mount_dir]),
        Step::WriteConf {
            dir: mount_dir.to_string(),
        },
        Step::Sync,
        cmd("umount", &[mount_dir]),
        Step::RemoveDir {
            dir: mount_dir.to_string(),
        },
    ]
}

#[cfg(test)]
pub fn persistence_conf_content() -> &'static str {
    PERSISTENCE_CONF
}

fn wait_for_path(path: &Path, secs: u64) -> Result<(), String> {
    let deadline = Instant::now() + Duration::from_secs(secs.max(1));
    while Instant::now() < deadline {
        if path.exists() {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    if path.exists() {
        Ok(())
    } else {
        Err(format!("{} did not appear after partitioning", path.display()))
    }
}

fn run_step(step: &Step) -> Result<(), String> {
    match step {
        Step::Run { prog, args } => {
            let status = std::process::Command::new(prog)
                .args(args)
                .status()
                .map_err(|e| format!("could not run {}: {}", prog, e))?;
            if status.success() {
                Ok(())
            } else {
                Err(format!(
                    "{} failed (exit status {})",
                    step.describe(),
                    status.code().unwrap_or(-1)
                ))
            }
        }
        Step::WaitFor { path, secs } => wait_for_path(Path::new(path), *secs),
        Step::WriteConf { dir } => {
            let path = Path::new(dir).join("persistence.conf");
            fs::write(&path, PERSISTENCE_CONF)
                .map_err(|e| format!("could not write {}: {}", path.display(), e))?;
            #[cfg(unix)]
            {
                use std::os::unix::fs::PermissionsExt;
                let _ = fs::set_permissions(&path, fs::Permissions::from_mode(0o644));
            }
            Ok(())
        }
        Step::Sync => {
            let _ = std::process::Command::new("sync").status();
            Ok(())
        }
        Step::RemoveDir { dir } => {
            let _ = fs::remove_dir(dir);
            Ok(())
        }
    }
}

pub fn execute_plan(steps: &[Step], dry_run: bool) -> Result<(), String> {
    for step in steps {
        println!("  + {}", step.describe());
        if dry_run {
            continue;
        }
        run_step(step).map_err(|e| {
            let _ = io::stdout().flush();
            format!("persistence setup failed: {}", e)
        })?;
    }
    Ok(())
}

fn prompt_line(prompt: &str) -> Result<String, String> {
    print!("{}", prompt);
    io::stdout().flush().ok();
    let mut line = String::new();
    io::stdin()
        .read_line(&mut line)
        .map_err(|e| format!("could not read input: {}", e))?;
    Ok(line.trim().to_string())
}

/// Pick the plan for a selected device, refusing anything mounted or unknown.
pub fn plan_for_path(
    path: &str,
    devices: &[BlockDevice],
    mount_dir: &str,
) -> Result<(BlockDevice, Vec<Step>), String> {
    let dev = devices
        .iter()
        .find(|d| d.path == path)
        .ok_or_else(|| format!("{} is not a supported block device", path))?;
    if !dev.mounts.is_empty() {
        return Err(format!(
            "{} is mounted on {}; unmount it first",
            dev.path,
            dev.mounts.join(", ")
        ));
    }
    if dev.is_disk {
        // Formatting the whole disk destroys every partition on it; refuse if
        // any of them is mounted (live medium, installed root, data disk).
        let mut busy: Vec<String> = dev.mounts.clone();
        if let Some(disk) = devices.iter().find(|d| d.is_disk && d.name == dev.name) {
            busy.extend(disk.mounts.iter().cloned());
        }
        for child in devices
            .iter()
            .filter(|d| d.parent.as_deref() == Some(dev.name.as_str()))
        {
            for m in &child.mounts {
                busy.push(format!("{} ({})", m, child.path));
            }
        }
        if !busy.is_empty() {
            return Err(format!(
                "{} has mounted partitions: {}; unmount them first (the running system or live medium cannot be erased here)",
                dev.path,
                busy.join(", ")
            ));
        }
    } else {
        if let Some(parent) = &dev.parent {
            if let Some(disk) = devices.iter().find(|d| d.is_disk && &d.name == parent) {
                let mut busy: Vec<String> = disk.mounts.clone();
                for part in devices
                    .iter()
                    .filter(|d| d.parent.as_deref() == Some(parent.as_str()) && d.path != dev.path)
                {
                    busy.extend(part.mounts.iter().cloned());
                }
                for m in busy {
                    if m == "/" || m.starts_with("/run/live") || m == "/boot" || m == "/boot/efi" {
                        return Err(format!(
                            "{} is on the running system or live medium ({} is mounted); refusing",
                            dev.path, m
                        ));
                    }
                }
            }
        }
    }
    let steps = if dev.is_disk {
        whole_disk_plan(&dev.path, dev.size_bytes, mount_dir)
    } else {
        partition_plan(&dev.path, mount_dir)
    };
    Ok((dev.clone(), steps))
}

pub fn run_setup(device_arg: Option<&str>, assume_yes: bool, dry_run: bool) -> Result<(), String> {
    let mounts_text = fs::read_to_string("/proc/mounts").unwrap_or_default();
    let mounts = parse_mount_pairs(&mounts_text);
    let devices = scan_devices(Path::new(SYS_BLOCK), Path::new(DEV_ROOT), &mounts);
    let cands = candidates(&devices);

    let chosen: String = if let Some(dev) = device_arg {
        dev.trim().to_string()
    } else {
        if cands.is_empty() {
            return Err(
                "no unused disks or partitions found. Plug in a USB stick, or pass --device /dev/sdX1"
                    .to_string(),
            );
        }
        println!("Unused devices you can turn into persistence storage:\n");
        println!("  {:<3} {:<14} {:<10} {:<16} {}", "#", "DEVICE", "SIZE", "TYPE", "MODEL");
        for (i, d) in cands.iter().enumerate() {
            println!(
                "  {:<3} {:<14} {:<10} {:<16} {}",
                i + 1,
                d.path,
                human_bytes(d.size_bytes),
                d.kind(),
                d.model
            );
        }
        println!();
        println!("Everything on the chosen device is erased.");
        let answer = prompt_line("Select a device by number (or type a path like /dev/sdb1, q to quit): ")?;
        if answer.eq_ignore_ascii_case("q") || answer.is_empty() {
            return Err("cancelled".to_string());
        }
        if let Ok(index) = answer.parse::<usize>() {
            if index == 0 || index > cands.len() {
                return Err(format!("no device number {}", index));
            }
            cands[index - 1].path.clone()
        } else {
            answer
        }
    };

    let mount_dir = format!("/tmp/olddeb-persist-{}", std::process::id());
    let (dev, steps) = plan_for_path(&chosen, &devices, &mount_dir)?;

    println!();
    if dev.is_disk {
        println!(
            "Target: {} ({} {}) - ALL partitions and data on this disk will be erased.",
            dev.path,
            human_bytes(dev.size_bytes),
            dev.kind()
        );
    } else {
        println!(
            "Target: {} ({} {}) - all data on this partition will be erased.",
            dev.path,
            human_bytes(dev.size_bytes),
            dev.kind()
        );
    }
    if !dev.mounts.is_empty() {
        return Err(format!("{} is mounted", dev.path));
    }
    if !dry_run && !assume_yes {
        let confirm = prompt_line(&format!("Type 'erase' to confirm writing to {}: ", dev.path))?;
        if confirm != "erase" {
            return Err("cancelled".to_string());
        }
    }
    if !dev.is_disk {
        println!(
            "Note: the partition will be formatted ext4 labelled 'persistence' and keep its position."
        );
    }
    if let Err(e) = fs::create_dir_all(&mount_dir) {
        return Err(format!("could not create {}: {}", mount_dir, e));
    }
    let result = execute_plan(&steps, dry_run);
    let _ = fs::remove_dir(&mount_dir);
    result?;

    if dry_run {
        println!("\nDry run: nothing was written.");
        return Ok(());
    }
    let target = if dev.is_disk {
        part1_path(&dev.path)
    } else {
        dev.path.clone()
    };
    println!();
    println!(
        "Persistence is ready on {}. Reboot the live medium; the next boot mounts it automatically.",
        target
    );
    println!("Check with: olddeb status   (Persistence: active on {})", target);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temp_dir(tag: &str) -> PathBuf {
        let n = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let p = std::env::temp_dir().join(format!("olddeb-persist-{}-{}", tag, n));
        fs::create_dir_all(&p).unwrap();
        p
    }

    #[test]
    fn partition_naming() {
        assert_eq!(part1_path("/dev/sdb"), "/dev/sdb1");
        assert_eq!(part1_path("/dev/vda"), "/dev/vda1");
        assert_eq!(part1_path("/dev/nvme0n1"), "/dev/nvme0n1p1");
        assert_eq!(part1_path("/dev/mmcblk0"), "/dev/mmcblk0p1");
    }

    #[test]
    fn scan_and_candidates_skip_busy_devices() {
        let root = temp_dir("scan");
        let sys = root.join("sys/block");
        let dev = root.join("dev");
        fs::create_dir_all(sys.join("sdb/device")).unwrap();
        fs::create_dir_all(sys.join("sdb/sdb1")).unwrap();
        fs::create_dir_all(sys.join("sdc/device")).unwrap();
        fs::create_dir_all(sys.join("sdc/sdc1")).unwrap();
        fs::create_dir_all(sys.join("loop0")).unwrap();
        fs::create_dir_all(&dev).unwrap();
        for n in ["sdb", "sdb1", "sdc", "sdc1"] {
            fs::write(dev.join(n), b"").unwrap();
        }
        // 8 GiB USB stick and a 16 GiB disk, sector counts.
        fs::write(sys.join("sdb/size"), format!("{}\n", 8 * 1024 * 1024 * 1024u64 / 512)).unwrap();
        fs::write(sys.join("sdb/removable"), "1\n").unwrap();
        fs::write(sys.join("sdb/device/model"), "  USB Flash Drive \n").unwrap();
        fs::write(sys.join("sdb/sdb1/size"), format!("{}\n", 4 * 1024 * 1024 * 1024u64 / 512)).unwrap();
        fs::write(sys.join("sdb/sdb1/partition"), "1\n").unwrap();
        fs::write(sys.join("sdc/size"), format!("{}\n", 16 * 1024 * 1024 * 1024u64 / 512)).unwrap();
        fs::write(sys.join("sdc/sdc1/size"), format!("{}\n", 8 * 1024 * 1024 * 1024u64 / 512)).unwrap();
        fs::write(sys.join("sdc/sdc1/partition"), "1\n").unwrap();
        fs::write(sys.join("loop0/size"), "1000\n").unwrap();

        let p_dev = dev.join("sdb1").to_string_lossy().to_string();
        let c_dev = dev.join("sdc1").to_string_lossy().to_string();
        let mounts = vec![
            (p_dev, "/run/live/medium".to_string()),
            (c_dev.clone(), "/data".to_string()),
        ];
        let devices = scan_devices(&sys, &dev, &mounts);
        assert!(devices.iter().all(|d| d.name != "loop0"));
        assert_eq!(devices.len(), 4);
        let sdb1 = devices.iter().find(|d| d.name == "sdb1").unwrap();
        assert_eq!(sdb1.parent.as_deref(), Some("sdb"));
        assert_eq!(sdb1.model, "USB Flash Drive");
        assert!(!sdb1.is_disk);
        assert_eq!(sdb1.mounts, vec!["/run/live/medium"]);

        // Both disks have a mounted partition (sdb1 is the live medium, sdc1
        // is a data disk), so nothing on them is offered for reformatting.
        let cands = candidates(&devices);
        assert!(cands.is_empty());

        // With no mounts, everything unmounted becomes a candidate.
        let all = scan_devices(&sys, &dev, &[]);
        assert_eq!(candidates(&all).len(), 4);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn plans_use_persistence_label_and_conf() {
        let plan = whole_disk_plan("/dev/sdb", 8 * 1024 * 1024 * 1024, "/tmp/mp");
        let text: Vec<String> = plan.iter().map(|s| s.describe()).collect();
        assert!(text[0].starts_with("wipefs -a /dev/sdb"));
        assert!(text[1].contains("parted --script --align optimal /dev/sdb mklabel msdos mkpart primary ext4 1MiB 100%"));
        assert!(text.iter().any(|t| t == "mkfs.ext4 -F -L persistence /dev/sdb1"));
        assert!(text.iter().any(|t| t == "mount /dev/sdb1 /tmp/mp"));
        assert!(text.iter().any(|t| t == "write /tmp/mp/persistence.conf: / union"));
        assert_eq!(persistence_conf_content(), "/ union\n");

        let big = whole_disk_plan("/dev/sdb", 4 * 1024 * 1024 * 1024 * 1024, "/tmp/mp");
        assert!(big[1].describe().contains("mklabel gpt"));

        let pp = partition_plan("/dev/sdc1", "/tmp/mp");
        let text: Vec<String> = pp.iter().map(|s| s.describe()).collect();
        assert_eq!(text[0], "wipefs -a /dev/sdc1");
        assert_eq!(text[1], "mkfs.ext4 -F -L persistence /dev/sdc1");
        assert!(text.contains(&"write /tmp/mp/persistence.conf: / union".to_string()));
    }

    #[test]
    fn mounted_targets_are_refused() {
        let bus = BlockDevice {
            name: "sdb".into(),
            path: "/dev/sdb".into(),
            size_bytes: 1000,
            is_disk: true,
            removable: true,
            model: String::new(),
            parent: None,
            mounts: vec![],
        };
        let p1 = BlockDevice {
            name: "sdb1".into(),
            path: "/dev/sdb1".into(),
            size_bytes: 500,
            is_disk: false,
            removable: true,
            model: String::new(),
            parent: Some("sdb".into()),
            mounts: vec!["/run/live/medium".into()],
        };
        let devices = vec![bus, p1];
        assert!(plan_for_path("/dev/sdb1", &devices, "/tmp/m").is_err());
        // Whole disk with a live-mounted partition is also refused because
        // it is the running medium.
        let err = plan_for_path("/dev/sdb", &devices, "/tmp/m").unwrap_err();
        assert!(err.contains("running system or live medium"));
        assert!(plan_for_path("/dev/sdz", &devices, "/tmp/m").is_err());
    }

    #[test]
    fn conf_file_is_written() {
        let root = temp_dir("conf");
        run_step(&Step::WriteConf {
            dir: root.to_string_lossy().to_string(),
        })
        .unwrap();
        assert_eq!(
            fs::read_to_string(root.join("persistence.conf")).unwrap(),
            "/ union\n"
        );
        let _ = fs::remove_dir_all(&root);
    }
}
