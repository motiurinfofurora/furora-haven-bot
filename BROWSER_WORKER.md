# Furora Haven Local Google Flow Browser Worker

## Stage 1 scope
This worker opens Google Flow in the user's existing Chrome **Profile 4** and lets the user confirm that the signed-in session is available. It does not generate videos yet, click Generate, bypass CAPTCHA/security checks, or export cookies/passwords.

## Requirements
- Windows with Google Chrome installed
- Python 3.11
- Playwright Python package: `py -3.11 -m pip install playwright`

No Playwright browser download is required for this stage because the worker launches the installed Chrome executable.

## Run
1. Close **all** Chrome windows (Chrome locks its profile while running).
2. Open Command Prompt in this repository folder.
3. Run: `py -3.11 browser_worker.py`
4. Confirm Google Flow is signed in in the opened browser.
5. Press Enter in Command Prompt to close the worker.

Default paths are configured for the profile path supplied by the user:
`C:\Users\Windows Pro\AppData\Local\Google\Chrome\User Data\Profile 4`

If Chrome is installed elsewhere, pass `--chrome "FULL_PATH_TO_chrome.exe"`.
If the profile changes, pass `--profile-dir "FULL_PATH_TO_PROFILE_FOLDER"`.

To validate local paths and the Python dependency without opening Chrome:
`py -3.11 browser_worker.py --check-only`

## Privacy and safety
- Do not commit Chrome profile folders, cookies, browser databases, passwords, or Google credentials.
- Keep the laptop awake and connected to the internet while the worker is running.
- The user must complete any Google login or verification manually.
