//! The local service: started with the window, reached over loopback with a key that changes every
//! time, and ended by closing its input. If this process dies, the pipe closes and it ends too.

use std::fmt::Write as _;
use std::{
    env,
    io::{BufRead, BufReader, Read, Write},
    net::{Ipv4Addr, TcpStream},
    path::PathBuf,
    process::{Child, ChildStdin, Command, Stdio},
    sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError},
    thread,
    time::Duration,
};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};

const START_LIMIT: Duration = Duration::from_secs(90);
const END_LIMIT: Duration = Duration::from_secs(10);

#[derive(Clone, Serialize)]
pub struct Connection {
    port: u16,
    token: String,
}

#[derive(Deserialize)]
struct Ready {
    port: u16,
}

enum State {
    Starting,
    Ready(u16),
    Failed(String),
}

struct Running {
    child: Option<Child>,
    /// Kept only to be dropped: that is how the service is told to end.
    input: Option<ChildStdin>,
    state: State,
    token: String,
}

pub struct Service {
    running: Mutex<Running>,
    changed: Condvar,
}

impl Service {
    pub fn new() -> Arc<Self> {
        Arc::new(Self {
            running: Mutex::new(Running {
                child: None,
                input: None,
                state: State::Starting,
                token: String::new(),
            }),
            changed: Condvar::new(),
        })
    }

    fn lock(&self) -> MutexGuard<'_, Running> {
        self.running.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Starts the service and returns at once. A thread waits for the line that says its port.
    pub fn start(self: &Arc<Self>, app: &AppHandle) {
        let token = new_token();
        let mut command = command(app);
        command
            .env("NEXUS_TOKEN", &token)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        without_console(&mut command);

        let mut running = self.lock();
        running.token = token;
        match command.spawn() {
            Ok(mut child) => {
                running.input = child.stdin.take();
                let output = child.stdout.take();
                running.child = Some(child);
                running.state = State::Starting;
                drop(running);
                if let Some(output) = output {
                    let service = Arc::clone(self);
                    thread::spawn(move || service.listen(BufReader::new(output)));
                }
            }
            Err(error) => {
                running.state = State::Failed(format!("The service could not be started: {error}"));
                drop(running);
                self.changed.notify_all();
            }
        }
    }

    fn listen(&self, mut output: impl BufRead) {
        let mut line = String::new();
        let state = match output.read_line(&mut line) {
            Ok(size) if size > 0 => serde_json::from_str::<Ready>(&line).map_or_else(
                |_| {
                    State::Failed(format!(
                        "The service said something unexpected: {}",
                        line.trim()
                    ))
                },
                |ready| State::Ready(ready.port),
            ),
            _ => State::Failed("The service ended before it was ready. Its log says why.".into()),
        };
        self.lock().state = state;
        self.changed.notify_all();
        // Nothing more is expected, but a full pipe would block the service.
        let _ = std::io::copy(&mut output, &mut std::io::sink());
    }

    pub fn connection(&self) -> Result<Connection, String> {
        let (running, waited) = self
            .changed
            .wait_timeout_while(self.lock(), START_LIMIT, |running| {
                matches!(running.state, State::Starting)
            })
            .unwrap_or_else(PoisonError::into_inner);
        match &running.state {
            State::Ready(port) => Ok(Connection {
                port: *port,
                token: running.token.clone(),
            }),
            State::Failed(reason) => Err(reason.clone()),
            State::Starting => {
                debug_assert!(waited.timed_out());
                Err("The service takes longer than expected to start.".into())
            }
        }
    }

    /// Lets the service finish what it is writing. After ten seconds it is ended.
    pub fn stop(&self) {
        let mut running = self.lock();
        running.input = None;
        let child = running.child.take();
        running.state = State::Starting;
        drop(running);
        if let Some(mut child) = child {
            let step = Duration::from_millis(50);
            let mut left = END_LIMIT;
            while left > Duration::ZERO {
                if matches!(child.try_wait(), Ok(Some(_)) | Err(_)) {
                    return;
                }
                thread::sleep(step);
                left = left.saturating_sub(step);
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    /// The emergency stop does not depend on a window: it goes straight to the service.
    pub fn stop_everything(&self) -> Result<(), String> {
        let Connection { port, token } = self.connection()?;
        let mut line =
            TcpStream::connect((Ipv4Addr::LOCALHOST, port)).map_err(|error| error.to_string())?;
        line.set_read_timeout(Some(END_LIMIT))
            .map_err(|error| error.to_string())?;
        write!(
            line,
            "POST /api/stop HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
             Content-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}"
        )
        .map_err(|error| error.to_string())?;
        let mut answer = String::new();
        line.read_to_string(&mut answer)
            .map_err(|error| error.to_string())?;
        if answer.starts_with("HTTP/1.1 200") {
            Ok(())
        } else {
            Err("The service refused to stop.".into())
        }
    }
}

fn new_token() -> String {
    let mut bytes = [0_u8; 32];
    getrandom::fill(&mut bytes).expect("the system has no source of randomness");
    bytes
        .iter()
        .fold(String::with_capacity(64), |mut key, byte| {
            let _ = write!(key, "{byte:02x}");
            key
        })
}

/// The installed service, or the one of a development checkout.
fn command(app: &AppHandle) -> Command {
    let name = if cfg!(windows) {
        "nexus-service.exe"
    } else {
        "nexus-service"
    };
    let bundled = app
        .path()
        .resource_dir()
        .map(|folder| folder.join("service").join(name))
        .ok()
        .filter(|program| program.is_file());
    let chosen = env::var_os("NEXUS_SERVICE").map(PathBuf::from).or(bundled);
    let mut command = Command::new(chosen.unwrap_or_else(|| {
        let scripts = if cfg!(windows) {
            "Scripts/nexus.exe"
        } else {
            "bin/nexus"
        };
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../backend/.venv")
            .join(scripts)
    }));
    command.args(["serve", "--with-window"]);
    if cfg!(debug_assertions) {
        command.arg("--dev");
    }
    command
}

#[cfg(windows)]
fn without_console(command: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    command.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(not(windows))]
fn without_console(_: &mut Command) {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_token_is_long_and_never_the_same() {
        let (first, second) = (new_token(), new_token());
        assert_eq!(first.len(), 64);
        assert_ne!(first, second);
    }

    #[test]
    fn the_port_is_read_from_the_first_line() {
        let service = Service::new();
        service.lock().token = "key".into();
        service.listen(&b"{\"port\": 5123, \"version\": \"0.1.0\"}\nlater output"[..]);
        let connection = service.connection().expect("a connection");
        assert_eq!((connection.port, connection.token.as_str()), (5123, "key"));
    }

    #[test]
    fn a_service_that_ends_early_is_reported() {
        let service = Service::new();
        service.listen(&b""[..]);
        assert!(
            service
                .connection()
                .is_err_and(|reason| reason.contains("before it was ready"))
        );
    }

    #[test]
    fn anything_else_on_the_first_line_is_an_error() {
        let service = Service::new();
        service.listen(&b"Traceback (most recent call last)\n"[..]);
        assert!(
            service
                .connection()
                .is_err_and(|reason| reason.contains("Traceback"))
        );
    }
}
