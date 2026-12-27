//! The windows: the main one, the small one that opens over any application, and the ring that
//! shows what NEXUS is about to use.

use std::{
    sync::atomic::{AtomicU64, Ordering},
    thread,
    time::Duration,
};

use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, PhysicalPosition, PhysicalSize,
    WebviewUrl, WebviewWindow, WebviewWindowBuilder, window::Color,
};

use crate::service::View;

pub const MAIN: &str = "main";
const OVERLAY: &str = "overlay";
const RING: &str = "ring";
const OVERLAY_SIZE: (f64, f64) = (760.0, 580.0);
/// Space around the control, in pixels, so the ring does not cover it.
const RING_MARGIN: i32 = 8;
const RING_TIME: Duration = Duration::from_millis(1400);

/// Windows are made on a thread of their own: on Windows, making one inside an event stops the program.
fn apart(app: &AppHandle, work: fn(&AppHandle) -> tauri::Result<()>) {
    let app = app.clone();
    thread::spawn(move || {
        if let Err(error) = work(&app) {
            eprintln!("A window could not be shown: {error}");
        }
    });
}

pub fn show_main(app: &AppHandle) {
    apart(app, |app| open_main(app, ""));
}

pub fn switch_overlay(app: &AppHandle) {
    apart(app, toggle_overlay);
}

pub fn summon(app: &AppHandle, view: View) {
    apart(
        app,
        match view {
            View::Overlay => call_overlay,
            View::Full => |app| open_main(app, "?immersive"),
        },
    );
}

pub fn dismiss(app: &AppHandle, everything: bool) {
    if let Some(window) = app.get_webview_window(OVERLAY) {
        // The page fades out first, and hides itself.
        let _ = window.emit("dismiss", ());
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

fn open_main(app: &AppHandle, how: &str) -> tauri::Result<()> {
    if let Some(window) = app.get_webview_window(MAIN) {
        window.unminimize()?;
        window.show()?;
        window.set_focus()?;
        return if how.is_empty() {
            Ok(())
        } else {
            window.emit("immersive", ())
        };
    }
    WebviewWindowBuilder::new(
        app,
        MAIN,
        WebviewUrl::App(format!("index.html{how}").into()),
    )
    .title("NEXUS")
    .inner_size(1320.0, 840.0)
    .min_inner_size(900.0, 620.0)
    .center()
    .decorations(false)
    .background_color(Color(7, 9, 11, 255))
    .build()?;
    Ok(())
}

/// A window that floats above the others and has no frame of its own.
fn floating(app: &AppHandle, name: &str, page: &str) -> tauri::Result<WebviewWindow> {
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
    builder.build()
}

/// By hand, with the shortcut: it takes the keyboard, because the user is about to write or speak.
fn toggle_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    if window.is_visible()? {
        return window.hide();
    }
    place(app, &window)?;
    window.show()?;
    window.set_focus()?;
    window.emit("overlay", ())
}

/// By voice: it appears without taking the keyboard from the program the user is in.
fn call_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    if !window.is_visible()? {
        place(app, &window)?;
        window.set_focusable(false)?;
        window.show()?;
        window.set_focusable(true)?;
    }
    window.emit("called", ())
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

static RINGS: AtomicU64 = AtomicU64::new(0);

/// Draws around a control for a moment. Clicks go through it.
pub fn show_ring(
    app: &AppHandle,
    left: i32,
    top: i32,
    width: i32,
    height: i32,
) -> tauri::Result<()> {
    let window = floating(app, RING, "index.html?ring")?;
    window.set_ignore_cursor_events(true)?;
    // The program that is about to be used keeps the keyboard.
    window.set_focusable(false)?;
    window.set_position(PhysicalPosition::new(left - RING_MARGIN, top - RING_MARGIN))?;
    window.set_size(PhysicalSize::new(
        u32::try_from(width + 2 * RING_MARGIN).unwrap_or(1),
        u32::try_from(height + 2 * RING_MARGIN).unwrap_or(1),
    ))?;
    window.show()?;
    let mine = RINGS.fetch_add(1, Ordering::Relaxed) + 1;
    thread::spawn(move || {
        thread::sleep(RING_TIME);
        // A newer ring keeps the window for itself.
        if RINGS.load(Ordering::Relaxed) == mine {
            let _ = window.hide();
        }
    });
    Ok(())
}
