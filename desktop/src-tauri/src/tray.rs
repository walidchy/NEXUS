//! The icon near the clock: it shows whether NEXUS listens, even when every window is closed.

use std::{sync::Arc, thread};

use tauri::{
    AppHandle, Manager, Wry,
    image::Image,
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
};

use crate::{service::Service, surfaces};

const ICON: &str = "nexus";
struct Microphone(CheckMenuItem<Wry>);
/// There is something to end only while NEXUS is in a conversation.
struct Sleep(MenuItem<Wry>);

pub fn create(app: &AppHandle) -> tauri::Result<()> {
    let microphone =
        CheckMenuItem::with_id(app, "microphone", "Microphone", true, false, None::<&str>)?;
    let sleep = MenuItem::with_id(app, "sleep", "Go to sleep", false, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &MenuItem::with_id(app, "open", "Open NEXUS", true, None::<&str>)?,
            &MenuItem::with_id(app, "speak", "Give an order", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &microphone,
            &sleep,
            &MenuItem::with_id(app, "stop", "Stop everything", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?,
        ],
    )?;
    app.manage(Microphone(microphone));
    app.manage(Sleep(sleep));
    let mut builder = TrayIconBuilder::with_id(ICON)
        .tooltip("NEXUS")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => surfaces::show_main(app),
            "speak" => surfaces::switch_overlay(app),
            "microphone" => {
                // Windows has already moved the mark. The service answers with what is really so.
                let wanted = app.state::<Microphone>().0.is_checked().unwrap_or_default();
                ask(app, move |service| service.set_microphone(wanted));
            }
            "sleep" => ask(app, Service::rest),
            "stop" => ask(app, Service::stop_everything),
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
                surfaces::show_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    Ok(())
}

/// Asks the service for something, without making the menu or the keyboard wait for the answer.
pub fn ask(app: &AppHandle, work: impl FnOnce(&Service) -> Result<(), String> + Send + 'static) {
    let service = Arc::clone(&app.state::<Arc<Service>>());
    thread::spawn(move || work(&service));
}

pub fn microphone(app: &AppHandle, open: bool, mode: &str) {
    let (says, picture) = match (open, mode) {
        (true, "sleeping") => (
            "NEXUS is resting, and hears its name",
            tauri::include_image!("icons/tray-rests.png"),
        ),
        (true, _) => (
            "NEXUS is listening",
            tauri::include_image!("icons/tray-listens.png"),
        ),
        (false, "error") => (
            "NEXUS has no microphone",
            tauri::include_image!("icons/tray-deaf.png"),
        ),
        (false, _) => (
            "NEXUS. The microphone is off",
            tauri::include_image!("icons/tray-off.png"),
        ),
    };
    // In a conversation: listening, hearing, thinking or speaking.
    let awake = open && mode != "sleeping";
    let _ = app.state::<Sleep>().0.set_enabled(awake);
    show(app, open, says, picture);
}

fn show(app: &AppHandle, open: bool, says: &str, picture: Image<'_>) {
    let _ = app.state::<Microphone>().0.set_checked(open);
    if let Some(icon) = app.tray_by_id(ICON) {
        let _ = icon.set_tooltip(Some(says));
        let _ = icon.set_icon(Some(picture));
    }
}
