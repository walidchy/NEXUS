//! The desktop shell. It owns the windows, the tray, the shortcut and the life of the service.
//! Everything NEXUS decides or does happens in the service, never here.

mod service;
mod surfaces;
mod tray;
mod update;

use std::sync::Arc;

use service::{Ask, Connection, Service};
use tauri::{AppHandle, Emitter, RunEvent, State, WindowEvent};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

/// Started with the system, NEXUS waits near the clock.
const HIDDEN: &str = "--hidden";

type Shared<'a> = State<'a, Arc<Service>>;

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

#[tauri::command]
async fn show_ring(
    app: AppHandle,
    left: i32,
    top: i32,
    width: i32,
    height: i32,
) -> Result<(), String> {
    surfaces::show_ring(&app, left, top, width, height).map_err(|error| error.to_string())
}

/// The few things the service may ask of the shell.
fn obey(app: &AppHandle, ask: Ask) {
    match ask {
        Ask::Summon { view } => surfaces::summon(app, view),
        Ask::Dismiss => surfaces::dismiss(app),
        Ask::Microphone { open, mode } => {
            if open {
                surfaces::prepare(app);
            }
            tray::microphone(app, open, &mode);
        }
        Ask::Configure {
            shortcut,
            start_with_system,
        } => configure(app, &shortcut, start_with_system),
        Ask::Install { path, sha256 } => {
            if let Err(problem) = update::install(app, &path, &sha256) {
                let _ = app.emit("update-failed", problem);
            }
        }
    }
}

fn configure(app: &AppHandle, shortcut: &str, start_with_system: bool) {
    let shortcuts = app.global_shortcut();
    let _ = shortcuts.unregister_all();
    // Another program may own it. NEXUS then works without it, and Settings says so.
    let taken = shortcut
        .parse::<Shortcut>()
        .map_err(|error| error.to_string())
        .and_then(|wanted| {
            shortcuts
                .register(wanted)
                .map_err(|error| error.to_string())
        })
        .is_err();
    let _ = app.emit("shortcut", taken);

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
    tauri::Builder::default()
        // A second start brings the first window to the front instead.
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            surfaces::show_main(app);
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_autostart::Builder::new().arg(HIDDEN).build())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _, event| {
                    if event.state() == ShortcutState::Pressed {
                        surfaces::switch_overlay(app);
                    }
                })
                .build(),
        )
        .manage(Arc::clone(&service))
        .invoke_handler(tauri::generate_handler![
            connection,
            restart_service,
            pick_folder,
            open_main,
            show_ring
        ])
        .setup(move |app| {
            tray::create(app.handle())?;
            service.start(app.handle());
            if !std::env::args().any(|argument| argument == HIDDEN) {
                surfaces::show_main(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Only the large window closes, which gives its memory back. NEXUS goes on near the clock.
            if let WindowEvent::CloseRequested { api, .. } = event
                && window.label() != surfaces::MAIN
            {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("NEXUS could not open a window")
        .run(move |_, event| match event {
            // The last window was closed. Quitting is something else, and has its own place in the menu.
            RunEvent::ExitRequested {
                code: None, api, ..
            } => api.prevent_exit(),
            RunEvent::Exit => ending.stop(),
            _ => {}
        });
}
