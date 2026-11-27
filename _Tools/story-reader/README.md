# Story Reader

Read the story you are writing on an e-reader or tablet, as a Kindle-like book: one page at a time, tap the right half of the screen for the next page and the left half for the previous one. It reads the chapter files every time the page loads, so you always see the draft as currently saved, with nothing to export. It never changes any file.

## Setup (once)

1. Install Python 3.8 or newer.
   - Windows: run `winget install -e --id Python.Python.3.13` in PowerShell, or use the python.org installer.
   - macOS: run `python3` once in Terminal and accept the install prompt.
   - Linux: usually already installed.
2. Start it from this folder.
   - Windows: double-click `Story Reader.bat`. For a desktop shortcut: right-click it → Show more options → Send to → Desktop (create shortcut).
   - macOS: double-click `Story Reader.command`. If it opens as text, run `chmod +x "Story Reader.command"` in Terminal once.
   - Linux: run `sh "Story Reader.command"`.
3. On the first run, allow incoming connections when the firewall asks. On Windows choose Private networks only, and check that your home Wi-Fi's network profile is set to Private (Settings → Network & internet → Wi-Fi → your network). On Linux with a firewall, allow TCP port 8765.
4. On the e-reader, open the address the window shows (for example `http://192.168.1.20:8765/`) and bookmark it.
5. Keep that address fixed: in your router's admin page, add a DHCP reservation (also called "static lease" or "address reservation") for the computer. Without it the address can change after a router restart and the bookmark stops working.

## Use

Start it, read, close the window when done. It uses nothing while closed.

- The bookmark opens a list of your active stories; tap one to read it.
- Arrow and page keys also turn pages.
- Each story reopens at the paragraph where you stopped, remembered by the e-reader's browser.
- Refresh to see the latest saved version.

**Home network only.** There is no password: while it runs, anyone on the same network can read your active drafts. Never run it on public Wi-Fi.

## What it reads

1. Stories: the vault's story folders with a `Chapters/` folder and `status: active` in `_Index.md`. Archived stories are skipped.
2. Chapters: `Chapters/*.md` in filename order. Each non-empty line is a paragraph, a blank line is a beat gap, and `---`, `***` or `* * *` lines are scene breaks. A chapter's title is its first-line `# ` heading, otherwise its `title:` property, otherwise "Chapter N".
3. Styling: `.claude/skills/story-kdp-export/assets/kindle-classic.css`, read live so the reader matches the ebook, with the bundled Gelasio font (`fonts/`, SIL Open Font License).

If the chapter format or the export stylesheet's location changes, `server.py` needs the same change.

## Troubleshooting

- The page will not load: check that the window is still open, that the computer and the e-reader are on the same network, that the address matches the one the window shows, and that the firewall allowed it.
- "Address already in use": start it on another port from a terminal opened in this folder (`_Tools/story-reader/`), e.g. `py -3 server.py --port 8800` (Windows) or `python3 server.py --port 8800`, and bookmark the new address.
- Do not start it from WSL: with WSL2's default networking, other devices cannot reach it. Use Windows' own Python, as the `.bat` does.
