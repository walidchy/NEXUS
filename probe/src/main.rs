//! A window that is called by voice must not take the keyboard. What does Windows do with each way to show it?
use std::{process::Command, sync::{Arc, Mutex}, thread::sleep, time::Duration};

use tao::{
    dpi::{LogicalPosition, LogicalSize},
    event::{Event, WindowEvent},
    event_loop::{ControlFlow, EventLoopBuilder},
    platform::windows::WindowExtWindows,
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

/// Which of the two is nearer to the eye.
fn over_notepad(handle: HWND) -> &'static str {
    let mut one = unsafe { GetTopWindow(std::ptr::null_mut()) };
    while !one.is_null() {
        if one == handle { return "over Notepad"; }
        if one == notepad() { return "BEHIND Notepad"; }
        one = unsafe { GetWindow(one, GW_HWNDNEXT) };
    }
    "nowhere"
}

type Kept = Arc<Mutex<Option<Window>>>;

fn main() {
    let run = EventLoopBuilder::<bool>::with_user_event().build();
    let kept: Kept = Arc::default();
    let (here, ask) = (Arc::clone(&kept), run.create_proxy());
    std::thread::spawn(move || {
        let make = || { let _ = ask.send_event(true); wait(1200); };
        let close = || { let _ = ask.send_event(false); wait(700); };
        let with = |act: &dyn Fn(&Window)| { if let Some(window) = here.lock().unwrap().as_ref() { act(window) } };
        let look = |what: &str| with(&|window| println!("    {what:44} {}, in front {}", over_notepad(window.hwnd() as HWND), front()));
        make();
        close();
        println!("somebody works in Notepad, and the program has no window:");
        open_notepad();
        for round in 1..=2 {
            println!("  round {round}");
            click(notepad());
            make();
            look("a new window");
            with(&|window| window.set_focus());
            wait(700);
            look("and set_focus");
            close();
            click(notepad());
            make();
            with(&|window| { window.set_always_on_top(true); window.set_always_on_top(false); });
            wait(700);
            look("a new window, on top and no longer");
            click(notepad());
            with(&|window| window.set_minimized(true));
            wait(700);
            click(notepad());
            with(&|window| { window.set_minimized(false); });
            wait(700);
            look("minimised, and back");
            with(&|window| window.set_focus());
            wait(700);
            look("and set_focus");
            click(notepad());
            look("behind Notepad by a click");
            with(&|window| { window.set_visible(true); window.set_focus(); });
            wait(700);
            look("shown and set_focus");
            close();
        }
        close_notepad();
        std::process::exit(0);
    });
    run.run(move |event, target, flow| {
        *flow = ControlFlow::Wait;
        match event {
            Event::UserEvent(true) => {
                let made = WindowBuilder::new().with_title("whole").with_inner_size(LogicalSize::new(900.0, 600.0)).with_decorations(false).with_position(LogicalPosition::new(60.0, 60.0)).build(target).unwrap();
                *kept.lock().unwrap() = Some(made);
            }
            Event::UserEvent(false) => *kept.lock().unwrap() = None,
            Event::WindowEvent { event: WindowEvent::Focused(has), .. } => println!("      (it {})", if has { "has the keyboard" } else { "lost it" }),
            _ => {}
        }
    });
}
