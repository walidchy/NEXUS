//! The windows: the main one, and the small one that opens over any application. The third, which shows what NEXUS is
//! about to use, is in `pointer.rs`.
//!
//! A window and the page inside it are hidden together. Windows hides only the window, and nobody else tells the
//! page: it would go on drawing all day for nobody.

use std::{
    sync::{
        Arc, Mutex, PoisonError,
        atomic::{AtomicBool, Ordering},
    },
    thread,
};

use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, Webview, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, Window, window::Color,
};

use crate::service::{Service, View};

pub const MAIN: &str = "main";
const OVERLAY: &str = "overlay";
const OVERLAY_SIZE: (f64, f64) = (760.0, 580.0);

/// Windows are made on a thread of their own: on Windows, making one inside an event stops the program.
fn apart(app: &AppHandle, work: fn(&AppHandle) -> tauri::Result<()>) {
    let app = app.clone();
    thread::spawn(move || {
        if let Err(error) = work(&app) {
            eprintln!("A window could not be shown: {error}");
        }
    });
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
            .filter(|window| {
                !window.is_visible().unwrap_or(true) || window.is_minimized().unwrap_or(false)
            })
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
    let window = WebviewWindowBuilder::new(app, MAIN, WebviewUrl::App("index.html".into()))
        .title("NEXUS")
        .inner_size(1320.0, 840.0)
        .min_inner_size(900.0, 620.0)
        .center()
        .decorations(false)
        .background_color(Color(7, 9, 11, 255))
        .build()?;
    tell(app);
    // Called by voice while somebody works in another program, it would open behind that one.
    window.set_focus()
}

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
        .visible(false);
    #[cfg(not(target_os = "macos"))]
    let builder = builder.transparent(true);
    let window = builder.build()?;
    // Made hidden, its page would be drawn all the same.
    vanish(&window)?;
    Ok(window)
}

/// By hand, with the shortcut: it takes the keyboard, because the user is about to write or speak.
fn toggle_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    if window.is_visible()? {
        return vanish(&window);
    }
    place(app, &window)?;
    appear(&window)?;
    window.set_focus()?;
    window.emit("overlay", ())
}

/// By voice: it appears without taking the keyboard from the program the user is in.
fn call_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    if !window.is_visible()? {
        place(app, &window)?;
        window.set_focusable(false)?;
        appear(&window)?;
        window.set_focusable(true)?;
    }
    window.emit("called", ())
}

/// The small window is always as large as it may ever have to be, and most of it is empty. What is empty is no part of
/// it: a click there is for the program below, and a mouse that lies there does not hold the window.
pub fn fit(window: &WebviewWindow, height: f64) -> tauri::Result<()> {
    if window.label() != OVERLAY {
        return Ok(());
    }
    let size = window.inner_size()?;
    let used = LogicalSize::new(0.0, height)
        .to_physical::<u32>(window.scale_factor()?)
        .height;
    shape(
        window,
        size.width,
        size.height.saturating_sub(used),
        size.height,
    )
}

/// Gives the window this shape: its whole width, from one height to another. Outside of it Windows draws nothing and
/// looks for the window below.
#[cfg(windows)]
fn shape(window: &WebviewWindow, width: u32, top: u32, bottom: u32) -> tauri::Result<()> {
    let own = window.hwnd()?;
    let failed = |error: winsafe::co::ERROR| std::io::Error::other(error.to_string());
    let points = |length: u32| i32::try_from(length).unwrap_or(i32::MAX);
    let mut done = Ok(());
    // Windows is asked for its windows because only it can make a handle that is safe to use.
    let _ = winsafe::EnumWindows(|found| {
        if found.ptr() != own.0 {
            return true;
        }
        done = winsafe::HRGN::CreateRectRgn(winsafe::RECT {
            left: 0,
            top: points(top),
            right: points(width),
            bottom: points(bottom),
        })
        .and_then(|mut area| {
            found.SetWindowRgn(&area, true)?;
            // It belongs to the window from now on.
            let _ = area.leak();
            Ok(())
        });
        false
    });
    done.map_err(|error| failed(error).into())
}

#[cfg(not(windows))]
fn shape(_: &WebviewWindow, _: u32, _: u32, _: u32) -> tauri::Result<()> {
    Ok(())
}

fn place(app: &AppHandle, window: &WebviewWindow) -> tauri::Result<()> {
    window.set_size(LogicalSize::new(OVERLAY_SIZE.0, OVERLAY_SIZE.1))?;
    if let Some(screen) = window.current_monitor()?.or(app.primary_monitor()?) {
        let scale = screen.scale_factor();
        let size = screen.size().to_logical::<f64>(scale);
        let origin = screen.position().to_logical::<f64>(scale);
        window.set_position(LogicalPosition::new(
            origin.x + (size.width - OVERLAY_SIZE.0) / 2.0,
            origin.y + size.height - OVERLAY_SIZE.1 - 64.0,
        ))?;
    }
    Ok(())
}
