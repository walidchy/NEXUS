//! Does with one window what it is told on its standard input. Somebody else clicks, types and looks.
use std::{io::BufRead, sync::{Arc, Mutex}};

use tao::{
    dpi::{LogicalPosition, LogicalSize},
    event::Event,
    event_loop::{ControlFlow, EventLoopBuilder},
    window::{Window, WindowBuilder},
};

fn main() {
    let run = EventLoopBuilder::<String>::with_user_event().build();
    let ask = run.create_proxy();
    let kept: Arc<Mutex<Option<Window>>> = Arc::default();
    let here = Arc::clone(&kept);
    std::thread::spawn(move || {
        for line in std::io::stdin().lock().lines().map_while(Result::ok) {
            match line.trim() {
                // Made and taken away where the events are; the rest from a thread of its own, as the program does it.
                "new" | "close" => { let _ = ask.send_event(line.trim().to_owned()); }
                told => if let Some(window) = here.lock().unwrap().as_ref() {
                    match told {
                        "focus" => window.set_focus(),
                        "top" => { window.set_always_on_top(true); window.set_always_on_top(false); }
                        "minimise" => window.set_minimized(true),
                        "restore" => window.set_minimized(false),
                        "show" => window.set_visible(true),
                        "hide" => window.set_visible(false),
                        other => println!("what is {other}?"),
                    }
                }
            }
        }
        std::process::exit(0);
    });
    run.run(move |event, target, flow| {
        *flow = ControlFlow::Wait;
        if let Event::UserEvent(told) = event {
            *kept.lock().unwrap() = (told == "new").then(|| WindowBuilder::new().with_title("NEXUS").with_inner_size(LogicalSize::new(1000.0, 700.0)).with_decorations(false).with_position(LogicalPosition::new(10.0, 0.0)).build(target).unwrap());
        }
    });
}
