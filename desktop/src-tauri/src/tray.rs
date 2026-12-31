//! The icon near the clock: it shows whether NEXUS listens, even when every window is closed.

use std::{
    sync::{Arc, Mutex},
    thread,
};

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
/// There is a door to close only while Phone Link is on.
struct Phone(MenuItem<Wry>);
/// What the icon says when the mouse rests on it: about the microphone, and about phones.
#[derive(Default)]
struct Says {
    microphone: String,
    phone: String,
}

pub fn create(app: &AppHandle) -> tauri::Result<()> {
    let microphone =
        CheckMenuItem::with_id(app, "microphone", "Microphone", true, false, None::<&str>)?;
    let sleep = MenuItem::with_id(app, "sleep", "Go to sleep", false, None::<&str>)?;
    let phone = MenuItem::with_id(app, "phone", "Phone Link is off", false, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &MenuItem::with_id(app, "open", "Open NEXUS", true, None::<&str>)?,
            &MenuItem::with_id(app, "speak", "Give an order", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &microphone,
            &sleep,
            &phone,
            &MenuItem::with_id(app, "stop", "Stop everything", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?,
        ],
    )?;
    app.manage(Microphone(microphone));
    app.manage(Sleep(sleep));
    app.manage(Phone(phone));
    app.manage(Mutex::new(Says {
        microphone: "NEXUS".into(),
        phone: String::new(),
    }));
    let mut builder = TrayIconBuilder::with_id(ICON)
        .tooltip("NEXUS")
        .menu(&menu)
        // In the bar at the top of a Mac every sign opens its menu.
        .show_menu_on_left_click(cfg!(target_os = "macos"))
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => surfaces::show_main(app),
            "speak" => surfaces::switch_overlay(app),
            "microphone" => {
                // Windows has already moved the mark. The service answers with what is really so.
                let wanted = app.state::<Microphone>().0.is_checked().unwrap_or_default();
                ask(app, move |service| service.set_microphone(wanted));
            }
            "sleep" => ask(app, Service::rest),
            "phone" => ask(app, Service::close_phone_link),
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
                && !cfg!(target_os = "macos")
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
        let _ = icon.set_icon(Some(picture));
    }
    say(app, |all| all.microphone = says.into());
}

/// Whether the door of Phone Link is open, and whether a phone is watching through it.
pub fn phone(app: &AppHandle, open: bool, watching: u32) {
    let item = &app.state::<Phone>().0;
    let _ = item.set_enabled(open);
    let _ = item.set_text(if open {
        "Turn Phone Link off"
    } else {
        "Phone Link is off"
    });
    say(app, |all| all.phone = phone_words(open, watching));
}

fn phone_words(open: bool, watching: u32) -> String {
    match (open, watching) {
        (false, _) => String::new(),
        (true, 0) => "Phone Link is on".into(),
        (true, 1) => "A phone is watching".into(),
        (true, many) => format!("{many} phones are watching"),
    }
}

fn say(app: &AppHandle, change: impl FnOnce(&mut Says)) {
    let state = app.state::<Mutex<Says>>();
    let Ok(mut all) = state.lock() else { return };
    change(&mut all);
    let words = tooltip(&all.microphone, &all.phone);
    if let Some(icon) = app.tray_by_id(ICON) {
        let _ = icon.set_tooltip(Some(words));
    }
}

fn tooltip(microphone: &str, phone: &str) -> String {
    if phone.is_empty() {
        microphone.into()
    } else {
        format!("{microphone}. {phone}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_icon_says_when_a_phone_is_watching() {
        assert_eq!(phone_words(false, 0), "");
        assert_eq!(phone_words(false, 2), "");
        assert_eq!(phone_words(true, 0), "Phone Link is on");
        assert_eq!(phone_words(true, 1), "A phone is watching");
        assert_eq!(phone_words(true, 3), "3 phones are watching");
    }

    #[test]
    fn both_things_fit_in_what_the_icon_says() {
        assert_eq!(tooltip("NEXUS is listening", ""), "NEXUS is listening");
        assert_eq!(
            tooltip(
                "NEXUS is resting, and hears its name",
                "A phone is watching"
            ),
            "NEXUS is resting, and hears its name. A phone is watching"
        );
    }
}
