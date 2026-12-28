//! A window that is called by voice must not take the keyboard. What does Windows do with each way to show it?
use std::{process::Command, sync::Arc, thread::sleep, time::Duration};

use tao::{
    dpi::{LogicalPosition, LogicalSize},
    event::{Event, WindowEvent},
    event_loop::{ControlFlow, EventLoop},
    platform::windows::{WindowBuilderExtWindows, WindowExtWindows},
    window::{Window, WindowBuilder},
};
use windows_sys::Win32::{
    Foundation::{HWND, RECT},
    UI::{Input::KeyboardAndMouse::*, WindowsAndMessaging::*},
};

fn title(handle: HWND) -> String {
    let mut text = [0u16; 128];
    let long = unsafe { GetWindowTextW(handle, text.as_mut_ptr(), 128) };
    if handle.is_null() { "nobody".into() } else { format!("[{}]", String::from_utf16_lossy(&text[..long.max(0) as usize])) }
}
fn front() -> String {
    title(unsafe { GetForegroundWindow() })
}
fn wait(ms: u64) {
    sleep(Duration::from_millis(ms));
}
fn click(handle: HWND) {
    unsafe {
        let mut place: RECT = std::mem::zeroed();
        GetWindowRect(handle, &mut place);
        SetCursorPos((place.left + place.right) / 2, place.bottom - 60);
        wait(100);
        for flag in [MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP] {
            let mut one: INPUT = std::mem::zeroed();
            one.r#type = INPUT_MOUSE;
            one.Anonymous.mi.dwFlags = flag;
            SendInput(1, &one, size_of::<INPUT>() as i32);
            wait(40);
        }
    }
    wait(700);
}
fn notepad() -> HWND {
    let class: Vec<u16> = "Notepad\0".encode_utf16().collect();
    unsafe { FindWindowW(class.as_ptr(), std::ptr::null()) }
}
fn open_notepad() {
    Command::new("notepad.exe").spawn().unwrap();
    for _ in 0..100 {
        wait(100);
        if !notepad().is_null() { break; }
    }
    wait(1500);
}
fn close_notepad() {
    let _ = Command::new("taskkill").args(["/F", "/IM", "notepad.exe"]).output();
    wait(1200);
}

fn before(small: &Window) {
    small.set_visible(false);
    small.set_focusable(true);
    wait(300);
}

fn ways(small: &Arc<Window>, again: &dyn Fn()) {
    let handle = small.hwnd() as HWND;
    let as_it_was = || {
        small.set_focusable(false);
        small.set_visible(true);
        wait(600);
        println!("    not focusable, shown:            in front {}", front());
        small.set_focusable(true);
        wait(600);
        println!("    then focusable again:            in front {}", front());
    };
    let new = || {
        small.set_focusable(false);
        small.set_visible(true);
        wait(600);
        println!("    not focusable, shown, left so:   in front {}", front());
        click(handle);
        println!("    clicked:                         in front {}", front());
        small.set_focusable(true);
        small.set_focus();
        wait(600);
        println!("    it takes the keyboard:           in front {}", front());
    };
    let plain = || {
        small.set_visible(true);
        wait(600);
        println!("    only shown:                      in front {}", front());
    };
    let quiet = || {
        unsafe { ShowWindow(handle, SW_SHOWNOACTIVATE) };
        wait(600);
        println!("    SW_SHOWNOACTIVATE:               in front {} visible {}", front(), unsafe { IsWindowVisible(handle) });
        unsafe { ShowWindow(handle, SW_HIDE) };
    };
    for way in [&as_it_was as &dyn Fn(), &new, &plain, &quiet] {
        before(small);
        again();
        println!("  before:                            in front {}", front());
        way();
    }
    before(small);
}

fn main() {
    let run = EventLoop::new();
    let whole = Arc::new(WindowBuilder::new().with_title("whole").with_inner_size(LogicalSize::new(900.0, 600.0)).with_position(LogicalPosition::new(60.0, 60.0)).build(&run).unwrap());
    let small = Arc::new(WindowBuilder::new().with_title("small").with_inner_size(LogicalSize::new(400.0, 200.0)).with_position(LogicalPosition::new(500.0, 420.0)).with_decorations(false).with_always_on_top(true).with_skip_taskbar(true).with_visible(false).with_focused(false).build(&run).unwrap());
    let (whole_too, small_too) = (Arc::clone(&whole), Arc::clone(&small));
    std::thread::spawn(move || {
        wait(1500);
        let mut lock = 0u32;
        unsafe { SystemParametersInfoW(SPI_GETFOREGROUNDLOCKTIMEOUT, 0, (&raw mut lock).cast(), 0) };
        println!("the lock on the foreground: {lock} ms");
        println!("somebody works in Notepad (clicked into it):");
        open_notepad();
        ways(&small_too, &|| click(notepad()));
        close_notepad();
        println!("the program itself has just opened Notepad:");
        ways(&small_too, &|| {
            close_notepad();
            click(whole_too.hwnd() as HWND);
            open_notepad();
        });
        close_notepad();
        println!("nobody is there, only the desktop:");
        whole_too.set_minimized(true);
        wait(500);
        ways(&small_too, &|| {
            let class: Vec<u16> = "Shell_TrayWnd\0".encode_utf16().collect();
            unsafe { SetForegroundWindow(FindWindowW(class.as_ptr(), std::ptr::null())) };
            wait(400);
        });
        std::process::exit(0);
    });
    run.run(move |event, _, flow| {
        *flow = ControlFlow::Wait;
        if let Event::WindowEvent { event: WindowEvent::Focused(has), window_id, .. } = event {
            println!("      ({} {})", if window_id == whole.id() { "whole" } else { "small" }, if has { "has the keyboard" } else { "lost it" });
        }
    });
}
