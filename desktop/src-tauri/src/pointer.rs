//! The pointer of NEXUS: it glides over the screen to what is about to be used, and a ring comes around that.
//!
//! It is a picture in a small window of its own, and not the mouse. The mouse stays where the user has it, until a
//! press has no other way.

use std::{
    sync::{
        Mutex, PoisonError,
        atomic::{AtomicU64, Ordering},
    },
    thread,
    time::{Duration, Instant},
};

use serde::Serialize;
use tauri::{
    AppHandle, Emitter, LogicalSize, Manager, PhysicalPosition, PhysicalSize, WebviewWindow,
};

use crate::{
    beside,
    service::Place,
    surfaces::{self, appear, floating, vanish},
};

const RING: &str = "ring";
/// Space around the thing, in points of the screen, so that the ring does not cover it.
const MARGIN: i32 = 8;
/// Room for the pointer, which hangs down to the right from the middle of the thing, on a screen at 100 %.
const POINTER: f64 = 36.0;
/// The way there and one picture of it. The service acts 350 ms after it has said where.
const WAY: Duration = Duration::from_millis(260);
const PICTURE: Duration = Duration::from_millis(13);
/// It stays there for so long, and the next one sets out from that place for so much longer.
const STAYS: Duration = Duration::from_millis(1400);
const REMEMBERED: Duration = Duration::from_secs(30);
/// The window is kept for so long after its last use.
const KEPT: Duration = Duration::from_secs(120);

/// What the page draws, in points of the screen, counted from the corner of its window.
#[derive(Clone, Copy, Serialize)]
pub struct Aim {
    width: i32,
    height: i32,
    x: i32,
    y: i32,
    glides: bool,
    number: u64,
}

struct Last {
    aim: Aim,
    middle: PhysicalPosition<i32>,
    came: Instant,
}

static LAST: Mutex<Option<Last>> = Mutex::new(None);
static NUMBERS: AtomicU64 = AtomicU64::new(0);

/// For the page, which may not have been awake yet when it was told.
pub fn aim() -> Option<Aim> {
    let last = LAST.lock().unwrap_or_else(PoisonError::into_inner);
    last.as_ref().map(|last| last.aim)
}

/// Its window is made ahead, while a model still looks where to press: a page takes a moment to come up.
pub fn prepare(app: &AppHandle) {
    let app = app.clone();
    thread::spawn(move || {
        if app.get_webview_window(RING).is_none() {
            let mine = NUMBERS.fetch_add(1, Ordering::Relaxed) + 1;
            told(window(&app).map(|window| rest(&window, mine)));
        }
    });
}

/// Shows what NEXUS is about to use. It works on a thread of its own, like everything that makes a window.
pub fn point(app: &AppHandle, place: Place) {
    let app = app.clone();
    thread::spawn(move || {
        #[cfg(target_os = "macos")]
        let place = as_drawn(&app, place);
        beside::let_through(&app, true);
        told(show(&app, place));
    });
}

/// A Mac counts the places of the screen in points, whatever they are drawn with. Windows are placed by what is drawn.
#[cfg(target_os = "macos")]
fn as_drawn(app: &AppHandle, place: Place) -> Place {
    let screen = app.primary_monitor().ok().flatten();
    let scale = screen.map_or(1.0, |screen| screen.scale_factor());
    let drawn = |length: i32| {
        PhysicalSize::new(f64::from(length) * scale, 0.0)
            .cast::<i32>()
            .width
    };
    Place {
        left: drawn(place.left),
        top: drawn(place.top),
        width: drawn(place.width),
        height: drawn(place.height),
        glides: place.glides,
    }
}

fn told(end: tauri::Result<()>) {
    if let Err(error) = end {
        eprintln!("The pointer could not be shown: {error}");
    }
}

/// Clicks go through it, and the program below keeps the keyboard.
fn window(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    static MAKING: Mutex<()> = Mutex::new(());
    let _one = MAKING.lock().unwrap_or_else(PoisonError::into_inner);
    let window = floating(app, RING, "index.html?ring")?;
    window.set_ignore_cursor_events(true)?;
    window.set_focusable(false)?;
    Ok(window)
}

fn show(app: &AppHandle, place: Place) -> tauri::Result<()> {
    let window = window(app)?;
    let Place { width, height, .. } = place;
    let middle = PhysicalPosition::new(place.left + width / 2, place.top + height / 2);
    let mine = NUMBERS.fetch_add(1, Ordering::Relaxed) + 1;
    let from = {
        let mut last = LAST.lock().unwrap_or_else(PoisonError::into_inner);
        let from = last
            .as_ref()
            .filter(|last| {
                place.glides && last.came.elapsed() < REMEMBERED && last.middle != middle
            })
            .map(|last| last.middle);
        let aim = Aim {
            width: width + 2 * MARGIN,
            height: height + 2 * MARGIN,
            x: MARGIN + width / 2,
            y: MARGIN + height / 2,
            glides: from.is_some(),
            number: mine,
        };
        *last = Some(Last {
            aim,
            middle,
            came: Instant::now(),
        });
        window.emit("aim", aim)?;
        // A page that has not begun yet asks for it by itself, and its window is not taken away then.
        surfaces::expected(&window, "aim");
        from
    };
    let room: i32 = LogicalSize::new(POINTER, POINTER)
        .to_physical(window.scale_factor()?)
        .width;
    window.set_size(PhysicalSize::new(
        long_enough(width, room),
        long_enough(height, room),
    ))?;
    let corner = PhysicalPosition::new(
        middle.x - width / 2 - MARGIN,
        middle.y - height / 2 - MARGIN,
    );
    let start = from.map_or(corner, |from| {
        PhysicalPosition::new(corner.x + from.x - middle.x, corner.y + from.y - middle.y)
    });
    window.set_position(start)?;
    appear(&window)?;
    if start != corner {
        go(&window, start, corner, mine);
    }
    thread::sleep(STAYS);
    // A newer one keeps the window for itself.
    if NUMBERS.load(Ordering::Relaxed) == mine {
        beside::let_through(app, false);
        vanish(&window)?;
        rest(&window, mine);
    }
    Ok(())
}

/// A page takes memory while it waits. It is given back when nothing was used for a while.
fn rest(window: &WebviewWindow, mine: u64) {
    thread::sleep(KEPT);
    if NUMBERS.load(Ordering::Relaxed) == mine {
        let _ = window.destroy();
    }
}

fn go(window: &WebviewWindow, from: PhysicalPosition<i32>, to: PhysicalPosition<i32>, mine: u64) {
    let began = Instant::now();
    loop {
        let share = began.elapsed().as_secs_f64() / WAY.as_secs_f64();
        if NUMBERS.load(Ordering::Relaxed) != mine
            || window.set_position(on_the_way(from, to, share)).is_err()
            || share >= 1.0
        {
            return;
        }
        thread::sleep(PICTURE);
    }
}

/// It sets out fast and arrives slowly, as a hand does.
fn on_the_way(
    from: PhysicalPosition<i32>,
    to: PhysicalPosition<i32>,
    share: f64,
) -> PhysicalPosition<i32> {
    let done = 1.0 - (1.0 - share.clamp(0.0, 1.0)).powi(3);
    let between = |from: i32, to: i32| f64::from(from) + f64::from(to - from) * done;
    PhysicalPosition::new(between(from.x, to.x), between(from.y, to.y)).cast()
}

/// The side of the window: the ring around the thing, or the pointer in the middle of it where the thing is small.
fn long_enough(side: i32, room: i32) -> u32 {
    u32::try_from((side + 2 * MARGIN).max(side / 2 + MARGIN + room)).unwrap_or(1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn it_begins_and_ends_where_it_should_and_never_turns_back() {
        let (from, to) = (
            PhysicalPosition::new(100, 900),
            PhysicalPosition::new(1500, 40),
        );
        let way: Vec<_> = (0..=20)
            .map(|step| on_the_way(from, to, f64::from(step) / 20.0))
            .collect();
        assert_eq!((way[0], way[20]), (from, to));
        assert!(
            way.windows(2)
                .all(|two| two[0].x <= two[1].x && two[0].y >= two[1].y)
        );
        // It is late in most cases, and then it is there.
        assert_eq!(on_the_way(from, to, 7.5), to);
    }

    #[test]
    fn the_window_holds_the_ring_and_the_pointer() {
        assert_eq!(long_enough(300, 36), 316);
        // On a small thing the pointer reaches beyond the ring.
        assert_eq!(long_enough(16, 36), 52);
        assert_eq!(long_enough(-900, 36), 1);
    }
}
