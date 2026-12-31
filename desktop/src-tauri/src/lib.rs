//! The desktop shell. It owns the windows, the tray, the shortcut and the life of the service.
//! Everything NEXUS decides or does happens in the service, never here.

mod beside;
mod pointer;
mod service;
mod surfaces;
mod tray;
mod update;

use std::sync::{Arc, Mutex};

use serde::Serialize;
use service::{Ask, Connection, Service};
use tauri::{AppHandle, Emitter, Manager, RunEvent, State, WebviewWindow, WindowEvent};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

/// Started with the system, NEXUS waits near the clock.
const HIDDEN: &str = "--hidden";

type Shared<'a> = State<'a, Arc<Service>>;

/// The two keys that work over any application, as Windows has accepted them.
#[derive(Default)]
struct Keys {
    stop: Option<Shortcut>,
    taken: Taken,
}

/// Which of the two another program already owns. NEXUS then works without that key, and Settings says so.
#[derive(Clone, Copy, Default, Serialize)]
struct Taken {
    call: bool,
    stop: bool,
}

#[tauri::command]
async fn connection(service: Shared<'_>) -> Result<Connection, String> {
    let service = Arc::clone(&service);
    tauri::async_runtime::spawn_blocking(move || service.connection())
        .await
        .map_err(|error| error.to_string())?
}

#[tauri::command]
async fn restart_service(app: AppHandle, service: Shared<'_>) -> Result<(), String> {
    let service = Arc::clone(&service);
    tauri::async_runtime::spawn_blocking(move || {
        service.stop();
        service.start(&app);
        surfaces::tell_again(&app);
    })
    .await
    .map_err(|error| error.to_string())
}

#[tauri::command]
async fn pick_folder(app: AppHandle) -> Option<String> {
    tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .blocking_pick_folder()
            .and_then(|folder| folder.into_path().ok())
            .map(|folder| folder.to_string_lossy().into_owned())
    })
    .await
    .ok()
    .flatten()
}

#[tauri::command]
fn open_main(app: AppHandle) {
    surfaces::show_main(&app);
}

/// The small window has faded out. It goes, and its page rests until it is called again.
#[tauri::command]
fn leave(window: WebviewWindow) -> Result<(), String> {
    surfaces::vanish(&window).map_err(|error| error.to_string())
}

/// The page of a small window listens now. It is told what it has missed.
#[tauri::command]
fn begun(window: WebviewWindow) -> Result<Option<&'static str>, String> {
    surfaces::begun(&window).map_err(|error| error.to_string())
}

/// So much of the small window is used now, counted from its lower edge in points of the page.
#[tauri::command]
fn fit(window: WebviewWindow, height: f64) -> Result<(), String> {
    if window.label() != surfaces::OVERLAY {
        return Ok(());
    }
    beside::fit(&window, height).map_err(|error| error.to_string())
}

/// For a window that opens after the keys were registered, and so missed the news.
#[tauri::command]
fn shortcuts(keys: State<'_, Mutex<Keys>>) -> Taken {
    keys.lock().map(|keys| keys.taken).unwrap_or_default()
}

/// What the page of the pointer has to draw now.
#[tauri::command]
fn aim() -> Option<pointer::Aim> {
    pointer::aim()
}

/// The few things the service may ask of the shell.
fn obey(app: &AppHandle, ask: Ask) {
    match ask {
        Ask::Summon { view } => surfaces::summon(app, view),
        Ask::Dismiss { everything, asked } => surfaces::dismiss(app, everything, asked),
        Ask::Microphone { open, mode } => {
            if open {
                surfaces::prepare(app);
            }
            tray::microphone(app, open, &mode);
        }
        Ask::Phone { open, watching } => tray::phone(app, open, watching),
        Ask::PointSoon => pointer::prepare(app),
        Ask::Point(place) => pointer::point(app, place),
        Ask::Configure {
            shortcut,
            stop_shortcut,
            start_with_system,
        } => configure(app, &shortcut, &stop_shortcut, start_with_system),
        Ask::Install { path, sha256 } => {
            if let Err(problem) = update::install(app, &path, &sha256) {
                let _ = app.emit("update-failed", problem);
            }
        }
    }
}

fn configure(app: &AppHandle, shortcut: &str, stop_shortcut: &str, start_with_system: bool) {
    let shortcuts = app.global_shortcut();
    let _ = shortcuts.unregister_all();
    let register = |wanted: &str| {
        let key = wanted.parse::<Shortcut>().ok()?;
        shortcuts.register(key).ok().map(|()| key)
    };
    let call = register(shortcut);
    // The same key for both would open NEXUS and stop it at once.
    let wanted = !stop_shortcut.trim().is_empty() && !stop_shortcut.eq_ignore_ascii_case(shortcut);
    let stop = if wanted {
        register(stop_shortcut)
    } else {
        None
    };
    let taken = Taken {
        call: call.is_none(),
        stop: wanted && stop.is_none(),
    };
    if let Ok(mut keys) = app.state::<Mutex<Keys>>().lock() {
        *keys = Keys { stop, taken };
    }
    let _ = app.emit("shortcuts", taken);

    let start = app.autolaunch();
    if start.is_enabled().unwrap_or(false) != start_with_system {
        let _ = if start_with_system {
            start.enable()
        } else {
            start.disable()
        };
    }
}

/// Opens the window and runs until the user quits from the tray.
///
/// # Panics
/// When the system cannot create a window at all.
pub fn run() {
    let service = Service::new();
    let ending = Arc::clone(&service);
    let nexus = tauri::Builder::default()
        // A second start brings the first window to the front instead.
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            surfaces::show_main(app);
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_autostart::Builder::new().arg(HIDDEN).build())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, pressed, event| {
                    if event.state() != ShortcutState::Pressed {
                        return;
                    }
                    let stop = app
                        .state::<Mutex<Keys>>()
                        .lock()
                        .is_ok_and(|keys| keys.stop.as_ref() == Some(pressed));
                    if stop {
                        // It must work when every window is closed, and when the page has stopped answering.
                        tray::ask(app, Service::stop_everything);
                    } else {
                        surfaces::switch_overlay(app);
                    }
                })
                .build(),
        )
        .manage(Arc::clone(&service))
        .manage(Mutex::new(Keys::default()))
        .invoke_handler(tauri::generate_handler![
            connection,
            restart_service,
            pick_folder,
            open_main,
            begun,
            leave,
            fit,
            shortcuts,
            aim
        ])
        .setup(move |app| {
            tray::create(app.handle())?;
            service.start(app.handle());
            if !std::env::args().any(|argument| argument == HIDDEN) {
                surfaces::show_main(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| match event {
            WindowEvent::Resized(_) => surfaces::resized(window),
            WindowEvent::Destroyed => {
                if window.label() == surfaces::MAIN {
                    surfaces::in_the_dock(window.app_handle(), false);
                }
                surfaces::tell(window.app_handle());
            }
            // Only the large window closes, which gives its memory back. NEXUS goes on near the clock, and closed
            // means quiet: its voice stops and the conversation is over.
            WindowEvent::CloseRequested { .. } if window.label() == surfaces::MAIN => {
                tray::ask(window.app_handle(), Service::rest);
            }
            WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                if let Some(window) = window.app_handle().get_webview_window(window.label()) {
                    let _ = surfaces::vanish(&window);
                }
            }
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("NEXUS could not open a window");
    // On a Mac it is in the Dock while its window is open, and before that in the bar at the top alone.
    #[cfg(target_os = "macos")]
    let nexus = {
        let mut nexus = nexus;
        nexus.set_activation_policy(tauri::ActivationPolicy::Accessory);
        nexus
    };
    nexus.run(move |app, event| {
        opened_again(app, &event);
        match event {
            // The last window was closed. Quitting is something else, and has its own place in the menu.
            RunEvent::ExitRequested {
                code: None, api, ..
            } => api.prevent_exit(),
            RunEvent::Exit => ending.stop(),
            _ => {}
        }
    });
}

/// On a Mac its sign in the Dock was pressed, or it was opened once more.
#[cfg(target_os = "macos")]
fn opened_again(app: &AppHandle, event: &RunEvent) {
    if let RunEvent::Reopen { .. } = event {
        surfaces::show_main(app);
    }
}

#[cfg(not(target_os = "macos"))]
fn opened_again(_: &AppHandle, _: &RunEvent) {}
