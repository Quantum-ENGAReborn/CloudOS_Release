"""Developer changelog. Edit this file (and OS_VERSION in core/theme.py) when you ship a new version:

1. add a new entry below (newest first) whose key equals the new version number,
2. set OS_VERSION in core/theme.py to the same number.

On the next start main.py's STARTUP_VERSION differs from OS_VERSION, so CloudOS announces the update, installs it
(taking UPDATE_DELAY_TIME seconds, set in core/theme.py), rewrites STARTUP_VERSION in main.py, and shows these notes
on a "Welcome to CloudOS V. x" screen.
"""

CHANGELOG = {
    "1.7": {
                    "date": "2026-12-18",
                    "title": "Final fix of the day",
                    "notes": [
                        "Fixed WinApps (Dont expect all the apps to work though)",
                        "Better Multitasking",
                    ],
                },
    "1.6": {
                    "date": "2026-12-18",
                    "title": "Windows Application",
                    "notes": [
                        "Added new Windows applications (In beta)",
                        "Browser mechanism is now more efficient."
                    ],
                },
    "1.5": {
                "date": "2026-12-18",
                "title": "Fixed update",
                "notes": [
                    "Fixed updates not properly configuring apps",
                ],
            },
    "1.4": {
            "date": "2026-12-18",
            "title": "True Update",
            "notes": [
                "Updates are now performed via our Github!",
                "Battery indicator fills to match the charge and only appears on computers that have a battery.",
            ],
        },
    "1.3": {
        "date": "2026-12-17",
        "title": "Smoother, with a real status tray",
        "notes": [
            "Taskbar tray now shows Wi-Fi status, a volume control (click for a slider, scroll to adjust) and battery level.",
            "Battery indicator fills to match the charge and only appears on computers that have a battery.",
            "Code Editor is now called Notepad.",
            "Lighter animated wallpaper that adapts to slower graphics and stops rendering when fully covered.",
        ],
    },
    "1.2": {
        "date": "2026-12-17",
        "title": "Light & dark, search, true full screen",
        "notes": [
            "Light, Dark and System themes: Settings > Appearance > Theme.",
            "Search bar in Files (Ctrl+F) and in the Import file picker; searches sub-folders too.",
            "Maximized windows now fill the whole screen and the taskbar hides.",
            "Move the pointer to the bottom edge and the taskbar slides back up; move away and it tucks away again.",
        ],
    },
    "1.1": {
        "date": "2026-12-13",
        "title": "A faster, cleaner desktop",
        "notes": [
            "New ChromeOS-style taskbar with a launcher button, pinned apps, running indicators and a status tray.",
            "Windows-style minimize, maximize and close buttons.",
            "Much smoother window dragging and animations; the animated wallpaper pauses while you move windows.",
            "Fixed the crash that happened when clicking minimize or maximize.",
            "Every dialog, menu, file picker, colour picker and tooltip now lives inside CloudOS - no more OS windows.",
            "Sharper rounded window corners.",
            "Automatic system updates with this changelog screen.",
        ],
    },
    "1.0": {
        "date": "2026-12-11",
        "title": "Welcome to CloudOS",
        "notes": [
            "First release: boot screen, first-run setup, window manager and animated wallpapers.",
            "Files with MP3 / MP4 playback and PDF preview, a Chromium browser, Messages with calls, and Settings.",
            "Run .opa apps written in Lua.",
        ],
    },
}
