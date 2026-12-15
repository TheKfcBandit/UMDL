# UMDL

[![Build](https://github.com/TheKfcBandit/UMDL/actions/workflows/build.yml/badge.svg)](https://github.com/TheKfcBandit/UMDL/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/TheKfcBandit/UMDL)](https://github.com/TheKfcBandit/UMDL/releases/latest)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

**Universal Media Downloader for iPhone and iPad.** Share a post or a video to UMDL and it is saved to your Photos at the best quality. One tap, no menus, unless you ask for them.

UMDL is a free and open-source Shortcut. Downloads run on your own device with [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [gallery-dl](https://github.com/mikf/gallery-dl) inside the free [a-Shell](https://apps.apple.com/app/a-shell/id1473805438) app. Nothing you share is sent to a UMDL server, because there isn't one.

> **Status: 1.9.0.** Confirmed on a device: setup, sign-in, private posts from Instagram and X, YouTube up to 4K60 HDR with the quality question, saving from a-Shell straight into Photos. Not yet reported from a device: Reddit read from the post's page (1.8), and the new large-download question (1.9). [docs/BEHAVIOR.md](docs/BEHAVIOR.md) keeps the list. Please [report](https://github.com/TheKfcBandit/UMDL/issues) what you find.

## Install

1. Install [a-Shell](https://apps.apple.com/app/a-shell/id1473805438) from the App Store and open it once.
2. On your iPhone or iPad, download `UMDL.shortcut` from the [latest release](https://github.com/TheKfcBandit/UMDL/releases/latest) and tap **Add Shortcut**.
3. Share a post or video to UMDL, or run it from the Shortcuts app, and tap **Quick setup**. a-Shell opens and installs the download tools, and the shared post is downloaded to an album named UMDL. That takes about two minutes. **Custom setup** opens the settings first.

Built for iOS and iPadOS 18 and later. Keep the shortcut's name as **UMDL**, and keep only one copy: a-Shell uses that name to hand results back. When updating, choose **Replace** if Shortcuts asks, or delete the old copy first.

The first few runs show permission prompts from iOS (run a-Shell, let a-Shell add to Photos, open links). Allow them and they stop.

## Use

In any app, tap **Share**, then **UMDL**. a-Shell opens, downloads, and saves to your album; then you are sent back with a notification saying so.

- **Videos** are saved at the highest resolution and frame rate available, or up to the limits you set. When the very best version would take a conversion and a smaller one would not, UMDL asks once which you want; a setting answers that for good.
- **Saved items** are named by their title and dated the day you downloaded them.
- **Posts with several photos or videos** are saved whole.
- **Playlists, albums, pools and profiles** with more than 10 items ask first, showing the title, the full count and what is in it: **All**, **First**, or **Custom**, where "1-3, 5" picks items one, two, three and five. They are saved in the link's order. You can change the number.
- **Audio and other files** Photos has no place for are kept in the Files app under *a-Shell › UMDL › Saved*. Everything goes there, untouched, if you set **Save to** to Files.
- **An interrupted download** carries on. Each one works in *a-Shell › UMDL › Working*; share the link again, or choose **Resume**, and what was already downloaded is not downloaded twice.

Open UMDL on its own, without sharing anything, for the menu:

| Menu item | What it does |
|---|---|
| Download | Downloads the link you copied last |
| Resume | Appears when a download was interrupted, and carries on from where it stopped |
| Settings | Where to save, resolution, frame rate, conversion, the ask-first limit, what happens when a download finishes, reset |
| Sign in | Private posts. UMDL confirms when the sign-in is saved |
| Status | Which sites are signed in, tool versions, storage, and a button to copy the log |
| Update tools | Installs the newest yt-dlp and gallery-dl now |
| About | Version, update check, project page |

Every screen, choice and message is described in [docs/BEHAVIOR.md](docs/BEHAVIOR.md).

## Quality

UMDL downloads the best version a site has. Two settings limit that, and both start at **Best**:

| Setting | Choices |
|---|---|
| Resolution | Best, or up to 2160p, 1440p, 1080p, 720p, 480p |
| Frame rate | Best, or up to 60 or 30 fps |

The file is then offered to Photos as it is. Most sites serve H.264, which Photos plays, so most downloads are saved untouched. If Photos refuses a file, the picture is converted to HEVC by your device's hardware at the best quality, same size and frame rate, HDR kept, and saved. The notification says so: "Converted AV1 → HEVC."

Between versions of the same size and frame rate, UMDL takes the one that costs least afterwards. That never costs quality: a 4K version is taken over a 1080p one whatever its format.

**YouTube above 1080p always needs a conversion for Photos.** It has only AV1 and VP9 up there, and Photos takes neither. So UMDL asks:

> **Higher quality available**
> 🎞️ 2160p60 · Converted
> ⚡ 1080p60 · Native
> 📁 2160p60 · Files

Native is the best version Photos plays without converting. Settings › *Conversion* sets a rule in place of the question: **Always** converts the best version for Photos; **Never** takes the best version and converts nothing, so what Photos cannot play is kept in Files as downloaded.

How long does a conversion take? On an iPhone 15 Pro or later, less than the video runs: those chips read AV1, and UMDL takes AV1 for that reason. A two-minute 4K60 HDR video took 103 seconds on an iPhone 16 Pro Max. Videos YouTube has only in VP9, and older iPhones, are much slower, because iOS reserves its VP9 decoder for apps Apple has granted it to. Either way a conversion only moves while a-Shell is on screen.

To skip all of this, set **Save to** to Files: the best version is kept exactly as downloaded, and nothing is converted.

[docs/BEHAVIOR.md](docs/BEHAVIOR.md#saving) has the flow chart.

## Signing in

Some posts need an account, and some sites (Instagram among them) often refuse downloads that are not signed in. Choose **Sign in** in the menu: a-Shell opens the site's sign-in page in its own browser. Sign in as usual. As soon as the site has stored the sign-in, UMDL brings you back to Shortcuts and says **Signed in to** *site*.

**Status** in the menu lists which sites are signed in at any time.

The sign-in is a cookie kept by a-Shell on your device. yt-dlp and gallery-dl read it from there. UMDL never sees your password and does not read a cookie's value, only which site it belongs to. Reddit is the one exception: Reddit answers Shortcuts and not a-Shell, so the helper hands your Reddit sign-in to the shortcut, which sends it to reddit.com and nowhere else, and only for a post Reddit will not show without it. Some sites, Google among them, do not allow signing in from an app's built-in browser.

Settings › *Reset* › **Sign out of all sites** deletes the cookie file the download tools read.

## If something goes wrong

A failed download returns to Shortcuts with the reason and these choices:

- **Try again**
- **Update tools and retry.** Sites change often, and a newer yt-dlp fixes most failures.
- **Sign in**
- **Copy details**, for a bug report. This includes the end of the helper's log

Other things worth knowing:

- **"There was a problem running the shortcut."** Versions before 1.6 could stop this way after a download, at the hand-over of the file from a-Shell to Shortcuts. Update UMDL: since 1.6 no file is handed over.
- **Is it set up properly?** Open **Status**. It shows the tool versions, whether GitHub can be reached, which sites are signed in, and the result of the last download. **Copy** puts all of it, and the log, on the clipboard.
- **You are left in a-Shell, or you left it.** Keep a-Shell in the foreground while it works; iOS pauses it otherwise. Coming back to a-Shell lets it carry on. If iOS closed it meanwhile, share the same link again or choose **Resume**: the files already downloaded are in *a-Shell › UMDL › Working* and are used as they are.
- **"Not saved to Photos."** The notification's last line says why, and the files are in the Files app under *a-Shell › UMDL › Saved*. If it says a-Shell is not allowed to add to Photos, allow it in the Settings app under a-Shell, Photos.
- **A conversion is slow.** See [Quality](#quality). Settings › *Conversion* › **Never** avoids it, with such videos kept in Files; so does saving to Files.
- **"Setup incomplete."** The helper or the download tools could not be downloaded. The message says which, and why. Check the connection and run UMDL again; it continues from where it stopped.
- **Items are in the library but not in the album.** Saving to an album needs fuller access to Photos than adding to the library. Allow it in the Settings app under a-Shell, Photos.
- **Start over.** Settings › *Reset* › **Remove everything** removes UMDL's files, the download tools and every sign-in from a-Shell. It leaves anything else you keep in a-Shell alone; deleting the a-Shell app removes that too.

## Privacy and security

- Links go from your device straight to the site being downloaded. For Reddit, Shortcuts itself asks reddit.com about the post (iOS asks your permission the first time); everything else is fetched by a-Shell.
- Nothing updates by itself. Setup downloads the helper script from this repository and yt-dlp and gallery-dl from PyPI. After that they change only when you choose **Update tools**, which upgrades the tools and fetches a newer helper script from this repository's `main` branch after checking that it compiles. If you would rather pin it, fork the repository and build from your fork.
- UMDL collects no analytics and has no account.

## How it works

The shortcut is the front end; a Python helper in a-Shell does the downloading and calls the shortcut back with the result. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the flow chart and the details. [docs/BEHAVIOR.md](docs/BEHAVIOR.md) describes every screen, with the setup flow chart. [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) lists what UMDL sets out to do and how each point is covered.

## Build it yourself

The shortcut is written in [Cherri](https://cherrilang.org) and lives in [`src/UMDL.cherri`](src/UMDL.cherri). See [docs/BUILDING.md](docs/BUILDING.md).

```sh
make test       # compile unsigned and run every test
make sign       # compile, sign and verify
```

Release files are built and signed by this repository's [CI](https://github.com/TheKfcBandit/UMDL/actions/workflows/build.yml). Signing goes through a third-party service, so CI reads the workflow back out of the signed file and publishes it only if it matches the build exactly.

## Credits

- [SW-DLT](https://github.com/net00-1/SW-DLT) by net00 showed how to drive yt-dlp and gallery-dl from a shortcut through a-Shell. UMDL follows the same pattern.
- [TVDL](https://tvdl.app) by Saif Al Falah was the model for the one-tap experience.
- [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://github.com/mikf/gallery-dl), [a-Shell](https://github.com/holzschu/a-shell) and [Cherri](https://github.com/electrikmilk/cherri) do the real work.

## Licence and fair use

MIT. See [LICENSE](LICENSE).

UMDL is a tool for saving media you have the right to save, such as your own posts or freely licensed work. Downloading other content may break a site's terms of service or the law where you live. That is your responsibility.
