use std::{
    io::{Read, Write},
    net::TcpStream,
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};
use tauri::Manager;

// Set at build time by scripts/build_desktop.sh; empty means never run docker compose.
const COMPOSE_DIR: &str = match option_env!("QD_COMPOSE_DIR") {
    Some(dir) => dir,
    None => "",
};
const PORT: u16 = 8888;

fn url() -> String {
    format!("http://127.0.0.1:{PORT}")
}

/// Apps opened from Finder get a short PATH, so look for docker in known places.
fn docker_bin() -> String {
    let home = std::env::var("HOME").unwrap_or_default();
    let candidates = [
        "/opt/homebrew/bin/docker".to_string(),
        "/usr/local/bin/docker".to_string(),
        format!("{home}/.orbstack/bin/docker"),
        "/Applications/Docker.app/Contents/Resources/bin/docker".to_string(),
    ];
    for c in candidates {
        if Path::new(&c).exists() {
            return c;
        }
    }
    "docker".to_string()
}

fn docker_cmd(dir: Option<&str>) -> Command {
    let home = std::env::var("HOME").unwrap_or_default();
    let path = format!(
        "/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:{home}/.orbstack/bin:{}",
        std::env::var("PATH").unwrap_or_default()
    );
    let mut c = Command::new(docker_bin());
    c.env("PATH", path).stdout(Stdio::null()).stderr(Stdio::null());
    if let Some(d) = dir {
        c.current_dir(d);
    }
    c
}

fn docker_running() -> bool {
    docker_cmd(None)
        .arg("info")
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

fn http_ok() -> bool {
    let addr = format!("127.0.0.1:{PORT}");
    let Ok(mut s) = TcpStream::connect_timeout(&addr.parse().unwrap(), Duration::from_secs(2))
    else {
        return false;
    };
    let _ = s.set_read_timeout(Some(Duration::from_secs(3)));
    if s.write_all(b"GET / HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").is_err() {
        return false;
    }
    let mut buf = [0u8; 64];
    let n = s.read(&mut buf).unwrap_or(0);
    let head = String::from_utf8_lossy(&buf[..n]);
    head.starts_with("HTTP/1.")
        && (head.contains(" 200") || head.contains(" 30") || head.contains(" 40"))
}

fn wait_until(timeout: Duration, f: fn() -> bool) -> bool {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if f() {
            return true;
        }
        thread::sleep(Duration::from_secs(2));
    }
    false
}

fn set_msg(win: &tauri::WebviewWindow, msg: &str) {
    let js = format!(
        "var e=document.getElementById('msg');if(e){{e.textContent={:?};}}",
        msg
    );
    let _ = win.eval(&js);
}

fn boot(win: tauri::WebviewWindow) {
    // 1. Already serving: go straight to the UI.
    if !http_ok() {
        // 2. Start the Docker runtime; containers with a restart policy come back with it.
        if !docker_running() {
            set_msg(&win, "正在启动 Docker...");
            for app in ["OrbStack", "Docker"] {
                let opened = Command::new("open")
                    .args(["-ga", app])
                    .status()
                    .map(|s| s.success())
                    .unwrap_or(false);
                if opened {
                    break;
                }
            }
            if !wait_until(Duration::from_secs(120), docker_running) {
                set_msg(&win, "Docker 未能启动,请手动打开 OrbStack 或 Docker Desktop 后重启本应用");
                return;
            }
        }

        // 3. Wait for the containers to recover.
        set_msg(&win, "等待 QuantDinger 服务就绪...");
        if !wait_until(Duration::from_secs(60), http_ok) {
            // 4. Still down: run docker compose up -d when the directory is known.
            if !COMPOSE_DIR.is_empty() && Path::new(COMPOSE_DIR).is_dir() {
                set_msg(&win, "正在启动容器...");
                let _ = docker_cmd(Some(COMPOSE_DIR))
                    .args(["compose", "up", "-d"])
                    .status();
                wait_until(Duration::from_secs(180), http_ok);
            }
        }
    }

    if http_ok() {
        let _ = win.eval(&format!("window.location.replace('{}')", url()));
    } else {
        set_msg(&win, "QuantDinger 服务未响应,请在终端检查 docker compose ps / logs");
    }
}

pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let win = app
                .get_webview_window("main")
                .expect("main window not found");
            thread::spawn(move || boot(win));
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
