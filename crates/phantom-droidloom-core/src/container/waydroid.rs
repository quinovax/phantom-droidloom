//! Waydroid container backend.
//!
//! This mirrors upstream Phantom's transport so existing Waydroid setups keep
//! working; droidloom is the new default but must not regress the old path.

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use crate::container::{command_error, Container, ContainerKind};
use crate::error::{PhantomError, Result};

const DEFAULT_SERVER_PORT: u16 = 27183;
const DEFAULT_CONTAINER_JAR: &str = "/data/local/tmp/phantom-server.jar";
const DEFAULT_CONTAINER_LOG: &str = "/data/local/tmp/phantom-server.log";

#[derive(Debug, Clone)]
pub struct WaydroidConfig {
    pub work_dir: PathBuf,
    pub host_port: u16,
    pub container_port: u16,
    pub container_jar: String,
    pub container_log: String,
}

impl Default for WaydroidConfig {
    fn default() -> Self {
        Self {
            work_dir: PathBuf::from("/var/lib/waydroid"),
            host_port: DEFAULT_SERVER_PORT,
            container_port: DEFAULT_SERVER_PORT,
            container_jar: DEFAULT_CONTAINER_JAR.to_string(),
            container_log: DEFAULT_CONTAINER_LOG.to_string(),
        }
    }
}

pub struct WaydroidContainer {
    config: WaydroidConfig,
    jar_source: Option<PathBuf>,
    server_class: String,
}

impl WaydroidContainer {
    pub fn new(config: WaydroidConfig) -> Self {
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

    fn waydroid(&self, args: &[&str]) -> Result<Output> {
        let output = Command::new("waydroid")
            .args(args)
            .output()
            .map_err(|e| PhantomError::Io(e))?;
        if !output.status.success() {
            return Err(command_error("waydroid", &output));
        }
        Ok(output)
    }

    fn shell(&self, script: &str) -> Result<Output> {
        self.waydroid(&["shell", "sh", "-c", script])
    }
}

impl Container for WaydroidContainer {
    fn kind(&self) -> ContainerKind {
        ContainerKind::Waydroid
    }

    fn exec(&self, command: &[&str]) -> Result<Output> {
        self.shell(&command.join(" "))
    }

    fn push(&self, local: &Path, remote: &str) -> Result<()> {
        let output = Command::new("waydroid")
            .arg("push")
            .arg(local)
            .arg(remote)
            .output()
            .map_err(|e| PhantomError::Io(e))?;
        if !output.status.success() {
            return Err(command_error("waydroid push", &output));
        }
        Ok(())
    }

    fn server_host(&self) -> Result<String> {
        let output = self.waydroid(&["status"])?;
        let text = String::from_utf8_lossy(&output.stdout);
        parse_status_ip(&text).ok_or_else(|| {
            PhantomError::TouchBackend(format!(
                "could not determine Waydroid container IP from 'waydroid status':\n{}",
                text
            ))
        })
    }

    fn server_port(&self) -> u16 {
        self.config.host_port
    }

    fn ensure_android_server(&self) -> Result<()> {
        if let Some(jar) = &self.jar_source {
            self.push(jar, &self.config.container_jar)?;
        }
        let script = format!(
            "CLASSPATH={jar} app_process / {cls} > {log} 2>&1 &",
            jar = self.config.container_jar,
            cls = self.server_class,
            log = self.config.container_log,
        );
        self.shell(&script)?;
        std::thread::sleep(std::time::Duration::from_millis(600));
        Ok(())
    }

    fn android_server_log(&self) -> Option<String> {
        self.shell(&format!("cat {} 2>/dev/null | tail -n 40", self.config.container_log))
            .ok()
            .map(|output| String::from_utf8_lossy(&output.stdout).to_string())
    }

    fn is_running(&self) -> bool {
        match self.waydroid(&["status"]) {
            Ok(output) => {
                let text = String::from_utf8_lossy(&output.stdout);
                text.contains("RUNNING")
            }
            Err(_) => false,
        }
    }

    fn screen_size(&self) -> Result<(u32, u32)> {
        let output = self.shell("wm size")?;
        let text = String::from_utf8_lossy(&output.stdout);
        crate::container::droidloom::parse_wm_size(&text).ok_or_else(|| {
            PhantomError::TouchBackend(format!("cannot parse wm size output: {}", text.trim()))
        })
    }
}

/// Parse the `IP address:` line out of `waydroid status`.
pub fn parse_status_ip(text: &str) -> Option<String> {
    for line in text.lines() {
        if let Some(rest) = line.split("IP address:").nth(1) {
            let ip = rest.trim();
            if !ip.is_empty() {
                return Some(ip.to_string());
            }
        }
    }
    None
}
