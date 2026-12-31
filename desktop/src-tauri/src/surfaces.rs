//! The windows: the main one, and the small one that opens over any application. The third, which shows what NEXUS is
//! about to use, is in `pointer.rs`.
//!
//! A window and the page inside it are hidden together. Windows hides only the window, and nobody else tells the
//! page: it would go on drawing all day for nobody.

use std::{
    collections::BTreeMap,
    sync::{
        Arc, Mutex, MutexGuard, PoisonError,
        atomic::{AtomicBool, Ordering},
    },
    thread,
};

use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, Webview, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, Window, utils::config::BackgroundThrottlingPolicy, window::Color,
};

use crate::{
    beside,
    service::{Service, View},
};

pub const MAIN: &str = "main";
pub const OVERLAY: &str = "overlay";
const OVERLAY_SIZE: (f64, f64) = (760.0, 580.0);
const MAIN_SIZE: (f64, f64) = (1320.0, 840.0);
/// So much of the screen stays free around it, so that it is seen to be a window.
const AROUND: f64 = 32.0;
/// A page that nobody sees draws nothing, and goes on listening. A Mac would stop it altogether, and it would only begin
/// when its window is already there.
const UNSEEN: BackgroundThrottlingPolicy = BackgroundThrottlingPolicy::Throttle;

/// Windows are made on a thread of their own: on Windows, making one inside an event stops the program.
fn apart(app: &AppHandle, work: fn(&AppHandle) -> tauri::Result<()>) {
    let app = app.clone();
    thread::spawn(move || {
        if let Err(error) = work(&app) {
            eprintln!("A window could not be shown: {error}");
        }
    });
}

/// The small windows whose pages have not begun yet, each with the word that it has missed meanwhile. A Mac begins a page
/// only when its window is seen, so until then the window is there, with nothing in it.
static EARLY: Mutex<BTreeMap<String, Option<&'static str>>> = Mutex::new(BTreeMap::new());

fn early() -> MutexGuard<'static, BTreeMap<String, Option<&'static str>>> {
    EARLY.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Whether somebody sees this window, and it is not only there so that its page begins.
fn is_seen(window: &WebviewWindow) -> bool {
    let begins = matches!(early().get(window.label()), Some(None));
    !begins && window.is_visible().unwrap_or(true) && !window.is_minimized().unwrap_or(false)
}

/// Leaves a word for a page that has not begun yet, and says whether there is such a page. This comes before its window is
/// shown: a page that begins and finds no word takes its window away, because nobody looks at it.
pub fn expected(window: &WebviewWindow, word: &'static str) -> bool {
    early()
        .get_mut(window.label())
        .map(|missed| *missed = Some(word))
        .is_some()
}

/// The page of a small window has begun and listens. It learns what it has missed, and with nothing missed its window rests.
pub fn begun(window: &WebviewWindow) -> tauri::Result<Option<&'static str>> {
    let missed = early().remove(window.label());
    if missed == Some(None) {
        vanish(window)?;
    }
    Ok(missed.flatten())
}

/// The page is awake before its window is there, so the window never comes up empty.
pub fn appear(window: &WebviewWindow) -> tauri::Result<()> {
    AsRef::<Webview>::as_ref(window).show()?;
    window.show()?;
    tell(window.app_handle());
    Ok(())
}

/// Takes a window from the screen, and lets its page rest until it is needed again.
pub fn vanish(window: &WebviewWindow) -> tauri::Result<()> {
    window.hide()?;
    AsRef::<Webview>::as_ref(window).hide()?;
    tell(window.app_handle());
    Ok(())
}

/// The large window was minimised or came back, by its own button, the taskbar or a key of Windows.
pub fn resized(window: &Window) {
    static RESTS: AtomicBool = AtomicBool::new(false);
    if window.label() != MAIN {
        return;
    }
    let rests = window.is_minimized().unwrap_or(false);
    // A window that is dragged larger comes here for every picture. Only a change is news for the page.
    if RESTS.swap(rests, Ordering::Relaxed) == rests {
        return;
    }
    if let Some(found) = window.app_handle().get_webview_window(MAIN) {
        let page: &Webview = found.as_ref();
        let _ = if rests { page.hide() } else { page.show() };
        // Windows gave the keyboard to the window while the page could not take it yet.
        if !rests && window.is_focused().unwrap_or(false) {
            let _ = page.set_focus();
        }
    }
    tell(window.app_handle());
}

/// How many windows are open and not on the screen, as the service was told last.
static TOLD: Mutex<Option<usize>> = Mutex::new(None);

/// The pages of hidden windows still listen to the news of the service. It is told how many they are, so that it does
/// not measure the computer every second for them. One thread at a time tells it and counts only then, so that the last
/// word is the true one.
pub fn tell(app: &AppHandle) {
    let app = app.clone();
    thread::spawn(move || {
        let mut told = TOLD.lock().unwrap_or_else(PoisonError::into_inner);
        let hidden = [MAIN, OVERLAY]
            .iter()
            .filter_map(|name| app.get_webview_window(name))
            .filter(|window| !is_seen(window))
            .count();
        if *told != Some(hidden) && app.state::<Arc<Service>>().hidden_windows(hidden).is_ok() {
            *told = Some(hidden);
        }
    });
}

/// A service that was started anew knows nothing yet.
pub fn tell_again(app: &AppHandle) {
    *TOLD.lock().unwrap_or_else(PoisonError::into_inner) = None;
    tell(app);
}

pub fn show_main(app: &AppHandle) {
    apart(app, open_main);
}

pub fn switch_overlay(app: &AppHandle) {
    apart(app, toggle_overlay);
}

pub fn summon(app: &AppHandle, view: View) {
    apart(
        app,
        match view {
            View::Overlay => call_overlay,
            View::Full => call_main,
            View::Aside => call_aside,
        },
    );
}

pub fn dismiss(app: &AppHandle, everything: bool, asked: bool) {
    if let Some(window) = app.get_webview_window(OVERLAY) {
        // The page fades out first, and hides itself.
        let _ = window.emit("dismiss", asked);
    }
    if everything && let Some(window) = app.get_webview_window(MAIN) {
        // The same as its own button: NEXUS goes on near the clock.
        let _ = window.close();
    }
}

/// The small window is ready before it is needed, so NEXUS appears the moment it is called.
pub fn prepare(app: &AppHandle) {
    apart(app, |app| {
        floating(app, OVERLAY, "index.html?overlay").map(|_| ())
    });
}

fn open_main(app: &AppHandle) -> tauri::Result<()> {
    if let Some(window) = app.get_webview_window(MAIN) {
        window.unminimize()?;
        appear(&window)?;
        return window.set_focus();
    }
    in_the_dock(app, true);
    let (width, height) = room(app);
    let builder = WebviewWindowBuilder::new(app, MAIN, WebviewUrl::App("index.html".into()))
        .title("NEXUS")
        .inner_size(width, height)
        .min_inner_size(width.min(900.0), height.min(620.0))
        .center()
        .background_throttling(UNSEEN)
        .background_color(Color(7, 9, 11, 255));
    // The page draws the bar on top. On a Mac the three buttons of the system stay in it, where everybody looks for them.
    #[cfg(target_os = "macos")]
    let builder = builder
        .title_bar_style(tauri::TitleBarStyle::Overlay)
        .hidden_title(true)
        .traffic_light_position(LogicalPosition::new(16.0, 22.0))
        .accept_first_mouse(true);
    #[cfg(not(target_os = "macos"))]
    let builder = builder.decorations(false);
    let window = builder.build()?;
    tell(app);
    // Called by voice while somebody works in another program, it would open behind that one.
    window.set_focus()
}

/// How large the window opens: as it is meant to be, or as the screen of a small laptop allows.
fn room(app: &AppHandle) -> (f64, f64) {
    let screen = app.primary_monitor().ok().flatten();
    screen.map_or(MAIN_SIZE, |screen| {
        let free = screen
            .work_area()
            .size
            .to_logical::<f64>(screen.scale_factor());
        (
            MAIN_SIZE.0.min(free.width - AROUND),
            MAIN_SIZE.1.min(free.height - AROUND),
        )
    })
}

/// On a Mac NEXUS stands in the Dock while its window is open. Closed, it goes on in the bar at the top, and nowhere else.
#[cfg(target_os = "macos")]
pub fn in_the_dock(app: &AppHandle, there: bool) {
    let _ = app.set_activation_policy(if there {
        tauri::ActivationPolicy::Regular
    } else {
        tauri::ActivationPolicy::Accessory
    });
}

#[cfg(not(target_os = "macos"))]
pub fn in_the_dock(_: &AppHandle, _: bool) {}

/// By voice, for whoever chose the whole window: it comes with the page on which NEXUS is seen to hear, and the small
/// one, which shows the same, goes.
fn call_main(app: &AppHandle) -> tauri::Result<()> {
    if let Some(small) = app.get_webview_window(OVERLAY) {
        vanish(&small)?;
    }
    open_main(app)?;
    app.emit_to(MAIN, "front", ())
}

/// Whether somebody works in this window. The window itself says no as soon as the page inside it has the keyboard, so
/// Windows is asked.
#[cfg(windows)]
fn in_front(window: &WebviewWindow) -> bool {
    let front = winsafe::HWND::GetForegroundWindow();
    window
        .hwnd()
        .is_ok_and(|own| front.is_some_and(|front| front.ptr() == own.0))
}

#[cfg(not(windows))]
fn in_front(window: &WebviewWindow) -> bool {
    window.is_focused().unwrap_or(false)
}

/// An answer, for whoever chose the whole window. It would cover the program that was just opened, so the small one
/// comes, and none at all where the whole one is in front.
fn call_aside(app: &AppHandle) -> tauri::Result<()> {
    if app
        .get_webview_window(MAIN)
        .is_some_and(|window| in_front(&window))
    {
        return Ok(());
    }
    call_overlay(app)
}

/// A window that floats above the others and has no frame of its own.
pub fn floating(app: &AppHandle, name: &str, page: &str) -> tauri::Result<WebviewWindow> {
    if let Some(window) = app.get_webview_window(name) {
        return Ok(window);
    }
    let builder = WebviewWindowBuilder::new(app, name, WebviewUrl::App(page.into()))
        .title("NEXUS")
        .decorations(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .resizable(false)
        .shadow(false)
        .transparent(true)
        .background_throttling(UNSEEN)
        .visible(false);
    // Whichever desktop the user is on.
    #[cfg(target_os = "macos")]
    let builder = builder.visible_on_all_workspaces(true);
    early().insert(name.to_owned(), None);
    let window = builder.build()?;
    if cfg!(target_os = "macos") {
        window.set_ignore_cursor_events(true)?;
        // The keyboard stays where it is.
        window.set_focusable(false)?;
        appear(&window)?;
        window.set_focusable(true)?;
    } else {
        // Made hidden, its page would be drawn all the same.
        vanish(&window)?;
    }
    Ok(window)
}

/// By hand, with the shortcut: it takes the keyboard, because the user is about to write or speak.
fn toggle_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    if is_seen(&window) {
        return vanish(&window);
    }
    let begins = expected(&window, "overlay");
    place(app, &window)?;
    appear(&window)?;
    beside::watch(&window);
    window.set_focus()?;
    if begins {
        return Ok(());
    }
    window.emit("overlay", ())
}

/// By voice: it appears without taking the keyboard from the program the user is in.
fn call_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    let seen = is_seen(&window);
    let begins = expected(&window, "called");
    if !seen {
        place(app, &window)?;
        window.set_focusable(false)?;
        appear(&window)?;
        beside::watch(&window);
        window.set_focusable(true)?;
    }
    if begins {
        return Ok(());
    }
    window.emit("called", ())
}

fn place(app: &AppHandle, window: &WebviewWindow) -> tauri::Result<()> {
    window.set_size(LogicalSize::new(OVERLAY_SIZE.0, OVERLAY_SIZE.1))?;
    if let Some(screen) = window.current_monitor()?.or(app.primary_monitor()?) {
        let scale = screen.scale_factor();
        // Without the taskbar, or the Dock.
        let free = screen.work_area();
        let size = free.size.to_logical::<f64>(scale);
        let origin = free.position.to_logical::<f64>(scale);
        window.set_position(LogicalPosition::new(
            origin.x + (size.width - OVERLAY_SIZE.0) / 2.0,
            origin.y + size.height - OVERLAY_SIZE.1 - 16.0,
        ))?;
    }
    Ok(())
}
