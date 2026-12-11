//! droidloom container backend.
//!
//! droidloom exposes a normal Android system over adb, so the transport is
//! plain adb rather than `waydroid shell`. Two droidloom specifics matter:
//!
//! 1. The cell's network only admits adb, so the in-container touch server is
//!    reached through `adb forward` instead of a container IP.
//! 2. Anything started through `adb shell` dies when that shell exits. The
//!    server must therefore be detached with `setsid nohup`.

use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

use crate::container::{command_error, Container, ContainerKind};
use crate::error::{PhantomError, Result};

const DEFAULT_SERVER_PORT: u16 = 27183;
const DEFAULT_CONTAINER_JAR: &str = "/data/local/tmp/phantom-server.jar";
const DEFAULT_CONTAINER_LOG: &str = "/data/local/tmp/phantom-server.log";

#[derive(Debug, Clone)]
pub struct DroidloomConfig {
    /// adb serial of the cell, e.g. `10.177.0.2:5555`.
    pub serial: String,
    /// Host-side port forwarded to the container touch server.
    pub host_port: u16,
    /// Port the container touch server binds inside the cell.
    pub container_port: u16,
    /// Jar path inside the container.
    pub container_jar: String,
    /// Log path inside the container.
    pub container_log: String,
}

impl Default for DroidloomConfig {
    fn default() -> Self {
        Self {
            serial: String::new(),
            host_port: DEFAULT_SERVER_PORT,
            container_port: DEFAULT_SERVER_PORT,
            container_jar: DEFAULT_CONTAINER_JAR.to_string(),
            container_log: DEFAULT_CONTAINER_LOG.to_string(),
        }
    }
}

pub struct DroidloomContainer {
    config: DroidloomConfig,
    jar_source: Option<PathBuf>,
    server_class: String,
}

impl DroidloomContainer {
    pub fn new(config: DroidloomConfig) -> Self {
        Self {
            config,
            jar_source: None,
            server_class: "com.phantom.server.PhantomServer".to_string(),
        }
    }

    pub fn with_jar(mut self, path: impl Into<PathBuf>) -> Self {
        self.jar_source = Some(path.into());
        self
    }

    pub fn with_server_class(mut self, class: impl Into<String>) -> Self {
        self.server_class = class.into();
        self
    }

    fn adb(&self, args: &[&str]) -> Result<Output> {
        let mut command = Command::new("adb");
        if !self.config.serial.is_empty() {
            command.arg("-s").arg(&self.config.serial);
        }
        command.args(args);
        let output = command
            .output()
            .map_err(|e| PhantomError::Io(e))?;
        Ok(output)
    }

    /// Run a shell command inside the cell.
    fn shell(&self, script: &str) -> Result<Output> {
        let output = self.adb(&["shell", script])?;
        if !output.status.success() {
            return Err(command_error("adb shell", &output));
        }
        Ok(output)
    }

    /// Establish `adb forward` so the host can reach the container server.
    pub fn ensure_forward(&self) -> Result<()> {
        let host = self.config.host_port.to_string();
        let target = format!("tcp:{}", self.config.container_port);
        let output = self.adb(&["forward", &format!("tcp:{host}"), &target])?;
        if !output.status.success() {
            return Err(command_error("adb forward", &output));
        }
        Ok(())
    }

    /// True when the forwarded port answers on the host.
    pub fn forward_reachable(&self) -> bool {
        use std::net::TcpStream;
        use std::time::Duration;

        let addr = format!("127.0.0.1:{}", self.config.host_port);
        let parsed = match addr.parse() {
            Ok(value) => value,
            Err(_) => return false,
        };
        TcpStream::connect_timeout(&parsed, Duration::from_millis(400)).is_ok()
    }

    /// True when the container itself is listening on the server port.
    fn container_listening(&self) -> bool {
        let script = format!("netstat -tln 2>/dev/null | grep ':{}'", self.config.container_port);
        match self.shell(&script) {
            Ok(output) => !output.stdout.is_empty(),
            Err(_) => false,
        }
    }

    /// Start the touch server detached from the adb session.
    fn start_server(&self) -> Result<()> {
        // The remote command is assembled without nested quoting:
        // the jar path, class name and log path are separate values.
        let script = format!(
            "setsid nohup sh -c \"CLASSPATH={jar} exec app_process / {cls}\" > {log} 2>&1 < /dev/null &",
            jar = self.config.container_jar,
            cls = self.server_class,
            log = self.config.container_log,
        );
        let output = self.adb(&["shell", &script])?;
        if !output.status.success() {
            return Err(command_error("adb shell (start touch server)", &output));
        }
        Ok(())
    }
}

impl Container for DroidloomContainer {
    fn kind(&self) -> ContainerKind {
        ContainerKind::Droidloom
    }

    fn exec(&self, command: &[&str]) -> Result<Output> {
        let script = command.join(" ");
        self.shell(&script)
    }

    fn push(&self, local: &Path, remote: &str) -> Result<()> {
        let mut args: Vec<String> = Vec::new();
        if !self.config.serial.is_empty() {
            args.push("-s".to_string());
            args.push(self.config.serial.clone());
        }
        args.push("push".to_string());
        args.push(local.display().to_string());
        args.push(remote.to_string());
        let output = Command::new("adb")
            .args(&args)
            .output()
            .map_err(|e| PhantomError::Io(e))?;
        if !output.status.success() {
            return Err(command_error("adb push", &output));
        }
        Ok(())
    }

    fn server_host(&self) -> Result<String> {
        Ok("127.0.0.1".to_string())
    }

    fn server_port(&self) -> u16 {
        self.config.host_port
    }

    fn ensure_android_server(&self) -> Result<()> {
        if let Some(jar) = &self.jar_source {
            self.push(jar, &self.config.container_jar)?;
        }
        if !self.container_listening() {
            self.start_server()?;
            // Give app_process a moment to bind the socket.
            for _ in 0..40 {
                if self.container_listening() {
                    break;
                }
                std::thread::sleep(std::time::Duration::from_millis(250));
            }
        }
        self.ensure_forward()?;
        for _ in 0..40 {
            if self.forward_reachable() {
                return Ok(());
            }
            std::thread::sleep(std::time::Duration::from_millis(250));
        }
        Err(PhantomError::TouchBackend(format!(
            "droidloom touch server did not become reachable on 127.0.0.1:{}",
            self.config.host_port
        )))
    }

    fn android_server_log(&self) -> Option<String> {
        let script = format!("cat {} 2>/dev/null | tail -n 40", self.config.container_log);
        self.shell(&script)
            .ok()
            .map(|output| String::from_utf8_lossy(&output.stdout).to_string())
    }

    fn ensure_forward(&self) -> Result<()> {
        DroidloomContainer::ensure_forward(self)
    }

    fn is_running(&self) -> bool {
        let output = match self.adb(&["get-state"]) {
            Ok(output) => output,
            Err(_) => return false,
        };
        if !output.status.success() {
            return false;
        }
        let text = String::from_utf8_lossy(&output.stdout);
        text.contains("device")
    }

    fn screen_size(&self) -> Result<(u32, u32)> {
        let output = self.shell("wm size")?;
        let text = String::from_utf8_lossy(&output.stdout);
        parse_wm_size(&text)
            .ok_or_else(|| PhantomError::TouchBackend(format!("cannot parse wm size output: {}", text.trim())))
    }
}

/// Parse `Physical size: 1920x1080` into pixels.
pub fn parse_wm_size(text: &str) -> Option<(u32, u32)> {
    for line in text.lines() {
        let line = line.trim();
        if let Some(rest) = line.strip_prefix("Physical size:") {
            let mut parts = rest.trim().split('x');
            let width = parts.next()?.trim().parse().ok()?;
            let height = parts.next()?.trim().parse().ok()?;
            return Some((width, height));
        }
    }
    None
}

/// Run a command with stdin closed, used for detaching helpers.
pub fn spawn_detached(program: &str, args: &[&str]) -> Result<()> {
    Command::new(program)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map(|_| ())
        .map_err(|e| PhantomError::Io(e))
}
