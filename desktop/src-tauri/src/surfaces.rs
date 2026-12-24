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

pub const MAIN: &str = "main";
const OVERLAY: &str = "overlay";
const RING: &str = "ring";
const OVERLAY_SIZE: (f64, f64) = (720.0, 420.0);
/// Space around the control, in pixels, so the ring does not cover it.
const RING_MARGIN: i32 = 8;
const RING_TIME: Duration = Duration::from_millis(1400);

pub fn open_main(app: &AppHandle) -> tauri::Result<()> {
    if let Some(window) = app.get_webview_window(MAIN) {
        window.unminimize()?;
        window.show()?;
        return window.set_focus();
    }
    WebviewWindowBuilder::new(app, MAIN, WebviewUrl::default())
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

pub fn toggle_overlay(app: &AppHandle) -> tauri::Result<()> {
    let window = floating(app, OVERLAY, "index.html?overlay")?;
    if window.is_visible()? {
        return window.hide();
    }
    window.set_size(LogicalSize::new(OVERLAY_SIZE.0, OVERLAY_SIZE.1))?;
    if let Some(screen) = window.current_monitor()?.or(app.primary_monitor()?) {
        let scale = screen.scale_factor();
        let size = screen.size().to_logical::<f64>(scale);
        let origin = screen.position().to_logical::<f64>(scale);
        window.set_position(LogicalPosition::new(
            origin.x + (size.width - OVERLAY_SIZE.0) / 2.0,
            origin.y + size.height - OVERLAY_SIZE.1 - 72.0,
        ))?;
    }
    window.show()?;
    window.set_focus()?;
    app.emit_to(OVERLAY, "overlay", ())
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
