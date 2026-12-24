//! The desktop shell. It owns the windows, the tray, the shortcut and the life of the service.
//! Everything NEXUS decides or does happens in the service, never here.

mod service;
mod surfaces;

use std::sync::Arc;

use service::{Connection, Service};
use tauri::{
    AppHandle, Manager, RunEvent, State, WindowEvent,
    menu::{Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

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
fn open_main(app: AppHandle) -> Result<(), String> {
    surfaces::open_main(&app).map_err(|error| error.to_string())
}

#[tauri::command]
fn show_ring(app: AppHandle, left: i32, top: i32, width: i32, height: i32) -> Result<(), String> {
    surfaces::show_ring(&app, left, top, width, height).map_err(|error| error.to_string())
}

fn shortcut() -> Shortcut {
    Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::Space)
}

fn tray(app: &AppHandle) -> tauri::Result<()> {
    let menu = Menu::with_items(
        app,
        &[
            &MenuItem::with_id(app, "open", "Open NEXUS", true, None::<&str>)?,
            &MenuItem::with_id(
                app,
                "speak",
                "Give an order\tCtrl+Alt+Space",
                true,
                None::<&str>,
            )?,
            &MenuItem::with_id(app, "stop", "Stop everything", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?,
        ],
    )?;
    let mut builder = TrayIconBuilder::new()
        .tooltip("NEXUS")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => drop(surfaces::open_main(app)),
            "speak" => drop(surfaces::toggle_overlay(app)),
            "stop" => {
                let service = Arc::clone(&app.state::<Arc<Service>>());
                std::thread::spawn(move || service.stop_everything());
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let _ = surfaces::open_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    Ok(())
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
            drop(surfaces::open_main(app));
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _, event| {
                    if event.state() == ShortcutState::Pressed {
                        let _ = surfaces::toggle_overlay(app);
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
            service.start(app.handle());
            surfaces::open_main(app.handle())?;
            tray(app.handle())?;
            // Another program may own the shortcut. NEXUS then works without it.
            let _ = app.global_shortcut().register(shortcut());
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the window keeps NEXUS in the tray, where reminders and automations go on.
            if let WindowEvent::CloseRequested { api, .. } = event
                && window.label() == surfaces::MAIN
            {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("NEXUS could not open a window")
        .run(move |_, event| {
            if matches!(event, RunEvent::Exit) {
                ending.stop();
            }
        });
}
