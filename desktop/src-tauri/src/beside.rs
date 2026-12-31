//! The small window is always as large as it may ever have to be, and most of it is empty. What is empty is no part of
//! it: a click there is for the program below, and a mouse that lies there does not hold the window.

pub use system::{fit, let_through, watch};

/// Windows gives a window a shape. Outside of it nothing is drawn, and Windows looks for the window below.
#[cfg(windows)]
mod system {
    use tauri::{AppHandle, LogicalSize, WebviewWindow};

    /// The window is used from its lower edge up to this height, in points of the page.
    pub fn fit(window: &WebviewWindow, height: f64) -> tauri::Result<()> {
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

    pub fn watch(_: &WebviewWindow) {}

    /// The service takes its own windows out of the way of its mouse by itself.
    pub fn let_through(_: &AppHandle, _: bool) {}
}

/// A Mac has no shapes to give. As long as the window is seen, NEXUS looks where the mouse is, and the window takes it
/// only where something is to be seen.
#[cfg(not(windows))]
mod system {
    use std::{
        sync::{
            Mutex, PoisonError,
            atomic::{AtomicBool, AtomicU64, Ordering},
        },
        thread,
        time::Duration,
    };

    use tauri::{AppHandle, Manager, WebviewWindow};

    use crate::surfaces::OVERLAY;

    const LOOKS: Duration = Duration::from_millis(60);

    static USED: Mutex<f64> = Mutex::new(0.0);
    static AWAY: AtomicBool = AtomicBool::new(false);
    static TIMES: AtomicU64 = AtomicU64::new(0);

    /// The window is used from its lower edge up to this height, in points.
    pub fn fit(window: &WebviewWindow, height: f64) -> tauri::Result<()> {
        *USED.lock().unwrap_or_else(PoisonError::into_inner) = height;
        look(window)
    }

    /// From the moment the window is shown until it goes.
    pub fn watch(window: &WebviewWindow) {
        let window = window.clone();
        let mine = TIMES.fetch_add(1, Ordering::Relaxed) + 1;
        thread::spawn(move || {
            while TIMES.load(Ordering::Relaxed) == mine
                && window.is_visible().unwrap_or(false)
                && look(&window).is_ok()
            {
                thread::sleep(LOOKS);
            }
        });
    }

    /// While NEXUS uses the mouse itself, nothing of its own is in the way.
    pub fn let_through(app: &AppHandle, through: bool) {
        AWAY.store(through, Ordering::Relaxed);
        if let Some(window) = app.get_webview_window(OVERLAY) {
            let _ = look(&window);
        }
    }

    fn look(window: &WebviewWindow) -> tauri::Result<()> {
        let through = AWAY.load(Ordering::Relaxed) || !lies_on(window)?;
        window.set_ignore_cursor_events(through)
    }

    fn lies_on(window: &WebviewWindow) -> tauri::Result<bool> {
        // The place of the mouse is counted as the first screen draws, and that of a window as its own screen does.
        let first = window
            .primary_monitor()?
            .map_or(1.0, |screen| screen.scale_factor());
        let mouse = window.cursor_position()?.to_logical::<f64>(first);
        let scale = window.scale_factor()?;
        let corner = window.outer_position()?.to_logical::<f64>(scale);
        let size = window.outer_size()?.to_logical::<f64>(scale);
        let used = *USED.lock().unwrap_or_else(PoisonError::into_inner);
        let up = corner.y + size.height - mouse.y;
        Ok((corner.x..corner.x + size.width).contains(&mouse.x) && (0.0..used).contains(&up))
    }
}
