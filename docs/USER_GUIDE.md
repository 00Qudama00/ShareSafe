# ShareSafe User Guide

This guide shows how to install and use ShareSafe. You do not need any technical knowledge.

**What ShareSafe does:** we often share screenshots of chats, bank receipts, university portals and
emails. Sometimes these show a phone number, CNIC, bank account, card number, CVV, OTP code or email address
that we did not want to share. ShareSafe finds these and helps you hide them before the picture is sent.
Everything is done on your own computer, nothing is uploaded.

---

## Part A: Windows app

### A1. Install

1. Open the **ShareSafe** folder (the one you downloaded and extracted).
2. Double-click **`Install ShareSafe.bat`**. A black window opens and does these steps by itself:
   - **[1/4]** checks Python
   - **[2/4]** installs ShareSafe's Python packages
   - **[3/4]** checks Tesseract (the program that reads text from pictures)
   - **[4/4]** creates shortcuts and starts ShareSafe
3. If it asks *"Install … now? (Y/N)"*, type **Y** and press **Enter**.
4. When you see **Done! ShareSafe is installed and running.**, press any key to close the window.

After installing:
- ShareSafe starts by itself whenever you turn on the computer.
- A blue **S** icon appears next to the clock. If you don't see it, click the small **^** arrow.
- **ShareSafe** is in the Start Menu and on the Desktop.
- When you right-click a picture you get **Check with ShareSafe**.

ShareSafe uses almost no power while waiting (about 55 MB memory and 0% CPU). It only wakes up
when a new picture is copied.

### A2. Checking screenshots (automatic)

Take a screenshot the way you always do: **Win + Shift + S**, **PrtScn** or **Alt + PrtScn**.

**If the screenshot has nothing private, nothing happens.** You can paste it as normal.

**If it shows private information, ShareSafe opens by itself:**

![ShareSafe found private info](screenshots/app_found_private_info.png)

- Private items are marked with **red boxes** and listed on the right.
- Grey items are things that only *look* like private info (for example an order number). They are not ticked.
- You can tick or untick any item.

Click **Hide info & copy image**. ShareSafe puts a safe copy on your clipboard and closes.
Now paste it (**Ctrl + V**) where you wanted to share it.

To see the safe copy before copying, tick **Preview the safe image**:

![Preview of the safe image](screenshots/app_preview_safe_image.png)

Other buttons:
- **Save safe copy…** saves the safe picture as a file. Your original picture is never changed.
- **Keep original** closes ShareSafe without changing anything.
- **More options** lets you hide extra areas by drawing a box, or pick blur / pixelate instead of a
  black box. (Black box is the safest. Blur and pixelate can sometimes be undone for short numbers.)

The window stays in front until your first click. Click inside it to use it, or click any other
window and ShareSafe moves behind it. You can open it again from the blue **S** icon.

### A3. Checking a saved picture

- Right-click the picture, then **Check with ShareSafe**
  (Windows 11: right-click, then **Show more options**, then **Check with ShareSafe**), or
- open ShareSafe and drag the picture into its window, or click **Check another image…**.

If nothing private is found you will see a green message:

![Nothing private found](screenshots/app_nothing_found.png)

If the picture is a photo with a hidden **GPS location** (phones save where a photo was taken),
ShareSafe tells you, and the safe copy will not include it.

### A4. The tray icon menu

Right-click the blue **S** next to the clock:

| Menu item | What it does |
|---|---|
| Open ShareSafe | Opens the window |
| Check a picture… | Choose a picture to check |
| Check screenshots automatically | Untick to pause ShareSafe |
| Start with Windows | Untick if you don't want it to start with the computer |
| Quit ShareSafe | Closes ShareSafe until you start it again from the Start Menu |

### A5. Remove

Double-click **`Uninstall ShareSafe.bat`**. It removes the shortcuts, the right-click option and the
start-up setting. (Python and Tesseract stay installed because other programs may use them.)

---

## Part B: Browser extension

The extension checks a picture **when you upload it to a website** (choosing a file, or dragging it
onto the page). The files you need are in the **`browser-extension`** folder.

### B1. Install in Chrome or Edge

1. Type `chrome://extensions` in the address bar (Edge: `edge://extensions`).
2. Turn on **Developer mode** (switch in the top right corner).
3. Click **Load unpacked**.
4. Choose the folder **`browser-extension\ShareSafe-Chrome`** (inside the ShareSafe folder).

### B2. Install in Firefox

1. Type `about:debugging#/runtime/this-firefox` in the address bar.
2. Click **Load Temporary Add-on…**.
3. Choose the file **`browser-extension\ShareSafe-Firefox.xpi`** (inside the ShareSafe folder).
4. Type `about:addons`, click **ShareSafe**, open **Permissions** and turn on
   **Access your data for all websites**.

Firefox removes temporary add-ons when it closes, so do these steps again after restarting Firefox.

### B3. Use

Upload a picture on any website as normal. ShareSafe checks it first (about 1 to 2 seconds).

- Nothing private: the upload continues by itself.
- Private info found: you see this warning:

![Extension warning](screenshots/extension_warning_chrome.png)

Choose:
- **Redact & upload safe copy**: the website gets the picture with the private parts blacked out.
- **Upload original anyway**: the website gets your picture unchanged.
- **Cancel upload**: nothing is uploaded.

Here a website (squoosh.app) received the safe copy:

![Website received the safe copy](screenshots/extension_safe_copy_on_website.png)

You can turn the extension off from its icon in the browser toolbar.

---

## Problems and fixes

| Problem | Fix |
|---|---|
| I don't see the blue **S** icon | Click **^** next to the clock. If it is not there, open **ShareSafe** from the Start Menu. |
| Screenshots are not checked | Right-click the **S** icon and make sure **Check screenshots automatically** is ticked. |
| Installer says Python or Tesseract is missing and can't install it | Install Python from python.org and Tesseract from the UB-Mannheim Tesseract page, then run the installer again. |
| Firefox says *"background.service_worker is currently disabled"* | You chose the wrong file. Choose **`browser-extension\ShareSafe-Firefox.xpi`**. |
| Firefox: no warning appears | Turn on **Access your data for all websites** in about:addons, ShareSafe, Permissions. |
| ShareSafe missed something | Use **More options**, **Hide another area** to draw a box yourself. Always have a quick look before sharing. |
| Something else | A log file is at `%LOCALAPPDATA%\ShareSafe\sharesafe.log` |

**Please note:** ShareSafe helps a lot, but it can miss text that is blurry, rotated, handwritten or in
Urdu script. It also cannot see inside the copy that the Snipping Tool may save in
*Pictures\Screenshots*; share the safe copy instead of that file.
