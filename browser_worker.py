#!/usr/bin/env python3
"""Local, user-supervised Google Flow browser worker for Furora Haven.

This first-stage worker only opens the user's existing Chrome profile and checks
that Google Flow is reachable. It does not automate generation, bypass access
controls, read/export cookies, or upload credentials.
"""
from __future__ import annotations

import argparse
import os
import sys
import ntpath
from pathlib import Path

DEFAULT_PROFILE_DIR = r"C:\Users\Windows Pro\AppData\Local\Google\Chrome\User Data\Profile 4"
DEFAULT_USER_DATA_DIR = str(Path(DEFAULT_PROFILE_DIR).parent)
DEFAULT_PROFILE_NAME = ntpath.basename(DEFAULT_PROFILE_DIR.rstrip('\\\\/'))
DEFAULT_CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DEFAULT_FLOW_URL = "https://labs.google/fx/tools/flow"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Open Google Flow in the selected local Chrome profile.")
    parser.add_argument("--profile-dir", default=os.environ.get("FURORA_CHROME_PROFILE", DEFAULT_PROFILE_DIR),
                        help="Full path to the Chrome profile folder (default: configured Profile 4).")
    parser.add_argument("--chrome", default=os.environ.get("FURORA_CHROME_EXE", DEFAULT_CHROME),
                        help="Path to chrome.exe.")
    parser.add_argument("--url", default=DEFAULT_FLOW_URL, help="Google Flow URL.")
    parser.add_argument("--check-only", action="store_true", help="Validate paths and dependencies without opening Chrome.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    profile_dir = Path(args.profile_dir).expanduser()
    chrome_exe = Path(args.chrome).expanduser()

    if not profile_dir.is_dir():
        print(f"ERROR: Chrome profile folder not found: {profile_dir}", file=sys.stderr)
        return 2
    if not chrome_exe.is_file():
        print(f"ERROR: Chrome executable not found: {chrome_exe}", file=sys.stderr)
        print("Set --chrome to the actual chrome.exe path.", file=sys.stderr)
        return 2

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("ERROR: Playwright is not installed. Run: py -3.11 -m pip install playwright", file=sys.stderr)
        return 3

    print(f"Chrome profile: {profile_dir}")
    print("Privacy: this worker does not print, export, or upload cookies/passwords.")
    if args.check_only:
        print("CHECK OK: profile, Chrome executable, and Playwright are available.")
        return 0

    print("Close ALL Chrome windows before continuing. This avoids Chrome profile-lock conflicts.")
    input("When Chrome is fully closed, press Enter to launch the Flow profile... ")

    user_data_dir = profile_dir.parent
    profile_name = profile_dir.name
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(user_data_dir),
                executable_path=str(chrome_exe),
                headless=False,
                args=[f"--profile-directory={profile_name}", "--no-first-run", "--no-default-browser-check"],
                viewport={"width": 1365, "height": 900},
            )
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(args.url, wait_until="domcontentloaded", timeout=90000)
            print("\nGoogle Flow page opened.")
            print(f"Page title: {page.title()}")
            print(f"Current URL: {page.url}")
            print("Check in the browser that your account is still signed in and Flow is accessible.")
            print("This first-stage worker does not click Generate or create videos.")
            input("After checking the page, press Enter here to close the worker... ")
            context.close()
        return 0
    except PlaywrightError as exc:
        message = str(exc)
        if "user data directory is already in use" in message.lower() or "profile appears to be in use" in message.lower():
            print("ERROR: Chrome profile is locked. Close every Chrome window and try again.", file=sys.stderr)
        else:
            print(f"ERROR: Browser launch/navigation failed: {message[:1200]}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("\nStopped by user.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
