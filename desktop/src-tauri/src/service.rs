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

/// The service did not start, and says why in a sentence for the user: another NEXUS is already running.
#[derive(Deserialize)]
struct Refused {
    refused: String,
}

/// What the service asks of the shell, one JSON line at a time. It never asks for more than this.
#[derive(Debug, Deserialize, PartialEq)]
#[serde(tag = "do", rename_all = "snake_case")]
pub enum Ask {
    /// NEXUS was called: show it.
    Summon {
        view: View,
    },
    /// The conversation is over. Told to turn off, NEXUS closes every window. Sent to rest by the user, and not by a
    /// silence, it goes also while the mouse lies on it.
    Dismiss {
        #[serde(default)]
        everything: bool,
        #[serde(default)]
        asked: bool,
    },
    Microphone {
        open: bool,
        mode: String,
    },
    Configure {
        shortcut: String,
        /// The emergency stop. A service from before it existed does not name one.
        #[serde(default)]
        stop_shortcut: String,
        start_with_system: bool,
    },
    /// Phone Link changed: whether its door is open, and how many phones are watching.
    Phone {
        open: bool,
        watching: u32,
    },
    /// Something on the screen will be used in a moment.
    PointSoon,
    /// This is about to be used: the pointer of NEXUS goes there.
    Point(Place),
    /// The user has confirmed an update that the service has downloaded and checked.
    Install {
        path: PathBuf,
        sha256: String,
    },
}

/// Something on the screen, in its points, and whether the pointer may be seen on its way there.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq)]
pub struct Place {
    pub left: i32,
    pub top: i32,
    pub width: i32,
    pub height: i32,
    pub glides: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum View {
    /// The small window, over whatever is there.
    Overlay,
    /// The whole window, in front of everything.
    Full,
    /// The small window, unless the whole one is in front and shows the same.
    Aside,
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
                    let (service, app) = (Arc::clone(self), app.clone());
                    thread::spawn(move || {
                        service.listen(BufReader::new(output), |ask| crate::obey(&app, ask));
                    });
                }
            }
            Err(error) => {
                running.state = State::Failed(format!("The service could not be started: {error}"));
                drop(running);
                self.changed.notify_all();
            }
        }
    }

    fn listen(&self, mut output: impl BufRead, obey: impl Fn(Ask)) {
        let mut line = String::new();
        let state = match output.read_line(&mut line) {
            Ok(size) if size > 0 => serde_json::from_str::<Ready>(&line).map_or_else(
                |_| {
                    serde_json::from_str::<Refused>(&line).map_or_else(
                        |_| {
                            State::Failed(format!(
                                "The service said something unexpected: {}",
                                line.trim()
                            ))
                        },
                        |answer| State::Failed(answer.refused),
                    )
                },
                |ready| State::Ready(ready.port),
            ),
            _ => State::Failed("The service ended before it was ready. Its log says why.".into()),
        };
        self.lock().state = state;
        self.changed.notify_all();
        // Until the service ends. A line that means nothing here is skipped: a full pipe would block it.
        for line in output.lines().map_while(Result::ok) {
            if let Ok(ask) = serde_json::from_str(&line) {
                obey(ask);
            }
        }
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
        self.send("POST", "/api/stop", "{}")
    }

    /// The conversation is over. NEXUS waits for its name again, with the microphone as it was.
    pub fn rest(&self) -> Result<(), String> {
        self.send("POST", "/api/voice/rest", "{}")
    }

    /// Closes the door of Phone Link at once. It is only ever opened in Settings, where it says what it opens.
    pub fn close_phone_link(&self) -> Result<(), String> {
        self.send("POST", "/api/phone/off", "{}")
    }

    /// How many windows are open and not on the screen. Nobody sees fresh readings of the computer in them.
    pub fn hidden_windows(&self, count: usize) -> Result<(), String> {
        let hidden = format!("{{\"hidden\":{count}}}");
        self.send("PUT", "/api/machine/windows", &hidden)
    }

    /// From the icon near the clock, so it works while every window is closed.
    pub fn set_microphone(&self, on: bool) -> Result<(), String> {
        let change = format!("{{\"voice\":{{\"microphone\":{on}}}}}");
        self.send("PATCH", "/api/settings", &change)
    }

    fn send(&self, method: &str, path: &str, body: &str) -> Result<(), String> {
        let Connection { port, token } = self.connection()?;
        let mut line =
            TcpStream::connect((Ipv4Addr::LOCALHOST, port)).map_err(|error| error.to_string())?;
        line.set_read_timeout(Some(END_LIMIT))
            .map_err(|error| error.to_string())?;
        write!(
            line,
            "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n\
             Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        )
        .map_err(|error| error.to_string())?;
        let mut answer = String::new();
        line.read_to_string(&mut answer)
            .map_err(|error| error.to_string())?;
        if answer.starts_with("HTTP/1.1 2") {
            Ok(())
        } else {
            Err("The service refused.".into())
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
        service.listen(
            &b"{\"port\": 5123, \"version\": \"0.1.0\"}\nlater output"[..],
            |_| (),
        );
        let connection = service.connection().expect("a connection");
        assert_eq!((connection.port, connection.token.as_str()), (5123, "key"));
    }

    #[test]
    fn a_service_that_ends_early_is_reported() {
        let service = Service::new();
        service.listen(&b""[..], |_| ());
        assert!(
            service
                .connection()
                .is_err_and(|reason| reason.contains("before it was ready"))
        );
    }

    #[test]
    fn a_service_that_refuses_to_start_says_why_in_its_own_words() {
        let service = Service::new();
        service.listen(
            &b"{\"refused\": \"NEXUS is already running on this computer.\"}\n"[..],
            |_| (),
        );
        assert_eq!(
            service.connection().err().as_deref(),
            Some("NEXUS is already running on this computer.")
        );
    }

    #[test]
    fn anything_else_on_the_first_line_is_an_error() {
        let service = Service::new();
        service.listen(&b"Traceback (most recent call last)\n"[..], |_| ());
        assert!(
            service
                .connection()
                .is_err_and(|reason| reason.contains("Traceback"))
        );
    }

    #[test]
    fn what_the_service_asks_is_understood_and_the_rest_is_skipped() {
        let asked = std::cell::RefCell::new(Vec::new());
        Service::new().listen(
            &b"{\"port\": 1}\n{\"do\": \"summon\", \"view\": \"overlay\"}\nnot json\n{\"do\": \"format_disk\"}\n\
               {\"do\": \"microphone\", \"open\": true, \"mode\": \"sleeping\"}\n{\"do\": \"dismiss\"}\n\
               {\"do\": \"dismiss\", \"everything\": true, \"asked\": true}\n\
               {\"do\": \"phone\", \"open\": true, \"watching\": 1}\n\
               {\"do\": \"point_soon\"}\n\
               {\"do\": \"point\", \"left\": -20, \"top\": 30, \"width\": 80, \"height\": 24, \"glides\": true}\n\
               {\"do\": \"summon\", \"view\": \"full\"}\n{\"do\": \"summon\", \"view\": \"aside\"}\n"[..],
            |ask| asked.borrow_mut().push(ask),
        );
        assert_eq!(
            asked.into_inner(),
            [
                Ask::Summon {
                    view: View::Overlay
                },
                Ask::Microphone {
                    open: true,
                    mode: "sleeping".into()
                },
                Ask::Dismiss {
                    everything: false,
                    asked: false
                },
                Ask::Dismiss {
                    everything: true,
                    asked: true
                },
                Ask::Phone {
                    open: true,
                    watching: 1
                },
                Ask::PointSoon,
                Ask::Point(Place {
                    left: -20,
                    top: 30,
                    width: 80,
                    height: 24,
                    glides: true
                }),
                Ask::Summon { view: View::Full },
                Ask::Summon { view: View::Aside }
            ]
        );
    }

    #[test]
    fn both_keys_are_read_and_an_older_service_names_only_one() {
        let asked = std::cell::RefCell::new(Vec::new());
        Service::new().listen(
            &b"{\"port\": 1}\n\
               {\"do\": \"configure\", \"shortcut\": \"Ctrl+Alt+Space\", \"stop_shortcut\": \"Ctrl+Alt+Backspace\", \"start_with_system\": true}\n\
               {\"do\": \"configure\", \"shortcut\": \"Ctrl+Alt+Space\", \"start_with_system\": false}\n"[..],
            |ask| asked.borrow_mut().push(ask),
        );
        assert_eq!(
            asked.into_inner(),
            [
                Ask::Configure {
                    shortcut: "Ctrl+Alt+Space".into(),
                    stop_shortcut: "Ctrl+Alt+Backspace".into(),
                    start_with_system: true
                },
                Ask::Configure {
                    shortcut: "Ctrl+Alt+Space".into(),
                    stop_shortcut: String::new(),
                    start_with_system: false
                }
            ]
        );
    }
}
