# Building, testing and releasing

## What you need

| To | You need |
|---|---|
| Compile | The [Cherri](https://github.com/electrikmilk/cherri) compiler. `brew install electrikmilk/cherri/cherri`, or `go install github.com/electrikmilk/cherri@98d5191ae121a6bcf663ed0e55495f4ee4c7a6e2` for the exact commit UMDL is verified against |
| Test | Python 3.9 or later, `dash`, and ffmpeg with ffprobe (tests that need a missing tool are skipped) |
| Sign | `curl` and Go (for the check afterwards), or a Mac |
| Redraw icons | `pip install pillow` |

Always run the compiler from the repository root. The menu icons are embedded by paths relative to where the compiler runs.

## Compile

```sh
cherri src/UMDL.cherri --skip-sign --debug
```

This writes `src/UMDL_unsigned.shortcut` and, because of `--debug`, `src/UMDL.plist`, which the flow tests read. `make build` does the same.

To read a build as pseudo-code:

```sh
python tools/dump_shortcut.py src/UMDL.plist
```

## Test

```sh
make test
# or
python -m unittest discover -s tests -v
```

| File | Covers |
|---|---|
| `tests/test_umdl.py` | The helper: link parsing, error classification, tool order, the Photos-ready pipeline against real media made with ffmpeg, and full runs with stand-in download tools |
| `tests/test_shortcut_flow.py` | The compiled shortcut, run in `tests/shortcut_sim.py` against the real helper: setup, one-tap download, large downloads, errors, recovery, every menu and setting |
| `tests/test_versions.py` | The version and repository name agree everywhere they are written |
| `tests/test_behavior_doc.py` | [BEHAVIOR.md](BEHAVIOR.md) and the shortcut agree: every label the shortcut can show is described, and every test the document names exists |

The flow tests are grouped by the section of BEHAVIOR.md they cover: `Onboarding`, `OneTap`, `LargeDownloads`, `Errors`, `Recovery`, `MainMenu`, `Settings`. When a screen changes, change the document, the shortcut and the test together.

The stand-ins in `tests/fakes` replace everything that would touch the network. `site/` holds stand-in yt-dlp and gallery-dl packages; `bin/pip` "installs" them, and can be told to fail or to install somewhere Python is not looking; `bin/curl` serves this repository's own files, and can be told the device is offline.

The simulator is a model of Shortcuts, not Shortcuts. It catches logic and protocol mistakes. It cannot tell you how iOS behaves. Before a release, run through [the device checklist](#device-checklist).

## Sign

iOS only imports signed shortcuts, and Apple's signing tool only works on a Mac that is signed in to iCloud. GitHub's build machines are not, so UMDL is signed by a signing service and then checked.

**With the Shortcuty signing service.** This is what CI and `make sign` use. It is free and needs no account: you upload the unsigned shortcut and get the signed one back. [API documentation](https://github.com/Shortcuty/Signing-Server-API-Documentation).

```sh
make sign
# which runs:
curl --fail --user-agent "UMDL (+https://github.com/TheKfcBandit/UMDL)" \
     --form 'file=@src/UMDL_unsigned.shortcut;filename=UMDL.shortcut' \
     --output dist/UMDL.shortcut https://sign.shortcuty.app/api/v1/sign
cd tools/verifysigned && go run . ../../src/UMDL_unsigned.shortcut ../../dist/UMDL.shortcut
```

Send a User-Agent that says who is calling: the one request made with curl's default was refused with `403`.

The service is run by a third party, so the result is not taken on trust. A signed shortcut is signed but not encrypted, and `tools/verifysigned` reads the workflow back out of it and compares it with the build, action for action. Signing itself changes two things, which the check allows: the Shortcuts version stamp, and an empty triggers list that Apple's tool drops. CI refuses to publish a signed file that differs in any other way.

Save the signed file as `UMDL.shortcut`. Shortcuts names an imported shortcut after its file, and UMDL has to be called UMDL.

**On a Mac.** Cherri signs with the built-in `shortcuts` command. The Mac must be signed in to iCloud.

```sh
cherri src/UMDL.cherri --share=anyone      # writes src/UMDL.shortcut
```

**In the Cherri Playground**, in a browser. Open [`playground/UMDL.cherri`](../playground/UMDL.cherri) on GitHub and press **Copy raw file**; it is the same source with the menu icons inlined. Paste it over the sample in the [Cherri Playground](https://playground.cherrilang.org), press the hammer to build, then the share icon and **Sign Shortcut**. A QR code and a download button appear. After changing `src/UMDL.cherri` or an icon, run `make playground` to refresh the copy; a test fails if you forget.

**With RoutineHub's HubSign.** This needs an API key from an account with a paid Developer membership. A key from a free account is refused with `401 Unauthorized`.

```sh
cherri src/UMDL.cherri --hubsign --routinehub-api-key=YOUR_KEY
```

## Continuous integration

`.github/workflows/build.yml` runs on every push and pull request:

1. **Compile and test.** The unsigned shortcut is attached to the run as `UMDL-unsigned`.
2. **Sign.** Sends the unsigned shortcut to the Shortcuty service, then runs `tools/verifysigned` on what comes back. If the contents differ from the build, the job fails. The signed shortcut is attached to the run as `UMDL`, with its SHA-256 in the run summary. If the service is unreachable and the repository has a `ROUTINEHUB_API_KEY` secret, HubSign is tried instead. If nothing could sign, the job still passes and says so.
3. **Release**, when you ask for one: creates the release for the version in `version.json` (or reuses one you made by hand) and attaches the signed shortcut. It fails if there is no signed shortcut. Three ways to ask:
   - On GitHub: **Actions › Build › Run workflow**, branch `main`, tick **Publish a release**.
   - Push a tag: `git tag v1.2.3 && git push origin v1.2.3`. The tag must match `version.json`.
   - Automatically: set the repository variable `AUTO_RELEASE` to `true` (**Settings › Secrets and variables › Actions › Variables**). From then on, a push to `main` whose `version.json` names a version with no release yet publishes it. A version that already has a release is left alone.

One push is one run. A push that arrives while an earlier run for the same branch is still going cancels the earlier one, so only the newest commit is built.

## Release

1. Add a section for the new version at the top of `CHANGELOG.md`, and run `make playground`.
2. Set the new version in three places: `@umdlVersion` in `src/UMDL.cherri`, `HELPER_VERSION` in `src/umdl.py` (if the helper changed) and `version.json`. `tests/test_versions.py` fails if they disagree.
3. Put one line in `version.json` `notes`. It is shown in the update prompt.
4. Run `make test` and the device checklist.
5. Commit and push to `main`. Wait for CI to pass.
6. Ask for the release: **Actions › Build › Run workflow**, tick **Publish a release**. Or push the tag. With `AUTO_RELEASE` set, step 5 does this by itself.
7. CI signs, verifies and publishes. If the signing service is down, run it again later, or sign another way and attach `UMDL.shortcut` to the release by hand.

Do steps 5 and 6 close together. `version.json` on `main` is what installed copies read, so pushing it announces the update to everyone, and the release should exist when people tap **Get the update**.

A helper-only fix needs no release: bump `HELPER_VERSION` and `helper` in `version.json`, push to `main`, and installed copies pick it up within a day.

## Device checklist

On an iPhone or iPad with a-Shell installed and UMDL not yet set up:

- [ ] Share a YouTube link to UMDL and choose **Quick setup**. Nothing else is asked, the tools install, the video lands in the UMDL album.
- [ ] Share a second link. No questions, saved, notification shown.
- [ ] Open UMDL from the Shortcuts app. The main menu appears at once, with icons, and no other message first.
- [ ] The first download asks to let a-Shell add to Photos. Allow it. The video is in the album, named by its title, dated today.
- [ ] Share a long video, 30 minutes or more. It is saved; nothing is kept in Files.
- [ ] Share a 4K YouTube link with **Conversion** at "Ask". **Higher quality available** names both sizes. Choose the converted one: a-Shell does not show "Reading link" working a second time, the video is saved at 2160p in the album under its title, and the notification says "1 converted". Copy the log from Status: "version:" shows what was chosen, "converted … in N s with …" the time and the arguments. If the video is HDR, check that Photos shows it as HDR.
- [ ] Share the same link and choose "as it is". The 1080p version is saved with no conversion.
- [ ] Set **Conversion** to "Never", then to "Always", and share the link each time. Nothing is asked.
- [ ] Set **Save to** to Files and share the link. Nothing is asked or converted; the file is in Files under a-Shell › UMDL › Saved, under its title, and plays there. With **When finished** set to open, the Files app opens at that folder.
- [ ] Set Resolution to 1080p and share the same link. No conversion; the saved video is 1080p.
- [ ] Settings: change Resolution, then Frame rate. The list comes back after each with the new value. **Done** closes it.
- [ ] Share a post with several images from X or Instagram.
- [ ] Share a Reddit post from the Reddit app: one with a photo, one with a gallery, one with a video. a-Shell shows "Reading post", the Reddit app does not open, and each is saved under the post's title. If one fails, **Copy log** shows where the browser was and what it saw.
- [ ] Open Status and read the "Web view" line: whether a-Shell's browser decodes VP9 in hardware.
- [ ] Share a playlist or pool with more than 10 items. The menu shows the title, the full count and what it holds. **Custom** with "1-3, 5" saves those four, in the link's order. Then **All**: the album shows them in the link's order.
- [ ] Share an audio link (SoundCloud). The file appears in Files under a-Shell › UMDL › Saved.
- [ ] Share a link to a page with nothing on it. The error menu appears; **Cancel** works.
- [ ] Try every menu item and every setting, against [BEHAVIOR.md](BEHAVIOR.md).
- [ ] Sign in. UMDL returns to Shortcuts and says "Signed in to" with the site's name. Then download a post that needs the sign-in.
- [ ] Settings › Reset › **Sign out of all sites**. Status shows no sign-ins; settings are unchanged.
- [ ] Settings › Reset › **Remove everything**, then run UMDL from the Shortcuts app and choose **Custom setup**. The settings list appears without a Reset row.
- [ ] Turn on Airplane Mode, remove everything, and run setup. **Setup incomplete** appears; with the connection back, the next run finishes setup without asking again.
- [ ] Start a long download, leave a-Shell, come back. It carries on. Do it again, this time closing a-Shell from the app switcher during a conversion; then open UMDL and choose **Resume**. Nothing is downloaded again and the video is saved once. The Files app shows the folder under a-Shell › UMDL › Working meanwhile, and not afterwards.
- [ ] In the Settings app, set a-Shell's access to Photos to None and share a link. The notification says nothing was added and why, and the file is in Files under a-Shell › UMDL › Saved.

## Layout

```
src/UMDL.cherri          the shortcut
src/umdl.py              the helper that runs in a-Shell
assets/icons/            menu icons, embedded at compile time
tools/make_icons.py      draws the icons
tools/dump_shortcut.py   prints a compiled shortcut as pseudo-code
tools/make_playground.py refreshes the single-file source
tools/verifysigned/      checks a signed shortcut against the build
playground/UMDL.cherri   the source as one file, for the Cherri Playground
tests/                   tests, the shortcut simulator, stand-in download tools
docs/                    requirements, architecture, behaviour, this file
version.json             what installed copies check for updates
CHANGELOG.md             what changed in each version
```

## After changing the helper

Run `make stamp`. The shortcut carries the helper's stamp and fetches its helper again when the stamp of the installed one differs; a test fails until the stamp matches `src/umdl.py`. A protocol change without this once left a new build talking to the previous build's helper, with no way out.

## The v2 branch

Work past 1.9.0 is on the branch `v2`; `main` is what installed shortcuts fetch their helper from, so it stays at the last finished version. CI builds `v2` on every push and never releases from it. A shortcut built from `v2` fetches its helper and `version.json` from `v2`.

To merge when it is ready: set `BRANCH = "main"` in `src/umdl.py`, replace `/UMDL/v2/` with `/UMDL/main/` in `src/UMDL.cherri`, remove `"branch"` from `version.json`, run `make playground` and the tests (one of them checks the three agree), then merge `v2` into `main`.
