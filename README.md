# Stark — free local desktop assistant (Windows prototype)

Stark is a floating, local-first Tkinter assistant. Capture is explicit, dry run is
the default, and a live step requires individual approval. This is a Windows prototype.

## Navigation preview

In the isolated stark-navigation folder launch Start-Stark.cmd. The existing
Verified Local shortcut still points at the previously tested editing branch.
The preview accepts one bounded request, for example:

- Open Notepad and type "Shopping list" then open Calculator
- Start Calculator then open Notepad
- Switch to "Calculator" (exact visible title, case sensitive)

Use Capture & propose. Workflow requests use native window identity and editor
readback without screenshots or model calls. Dry run previews one step without
changing the desktop. For live use, disable Dry run before proposing. Inspect
the application or edit and approve each step. After success the next proposal
appears automatically. Stop or Reject discards the workflow. Already executed
actions cannot be undone by Stop.

Only installed system launchers for Notepad and Calculator are eligible.
Switching requires a unique, enabled, non-minimized supported window. A verified
launch means a matching application became or was foreground, not proof of a
new instance. Windows can restore existing tabs. Use disposable documents.
Typing requires blank Notepad with no selection. Quoted multiline ASCII text
creates separately approved lines and Enter steps. The workflow limit is 16
steps, 500 characters per text action, 1500 characters per task. Keep Stark
floating. On uncertainty, inspect the target before Capture & propose. Fresh
readback can confirm an already completed edit or offer an unchanged edit for
new review. Partial changes block progress. Unconfirmed launches require a new
task to avoid duplicate launches. No arbitrary launch arguments are accepted.

This is a constrained grammar. Calculator supports launch and switching only.
Other free-form requests retain the older vision path described below and may
capture the display. The live test confirmed the Notepad edit and Calculator launch. The updated
Calculator identity check was verified separately against the running window. Windows versions that use an unsupported app host may fail identity
checks. The installed runtime and the sibling virtual environment are required.

## Verified editing branch

Double-click Start-Stark.cmd for dry run by default. This uses the local .venv or
the sibling free-desktop-agent checkout's .venv. Run Start-Stark.cmd --self-test
to open a simulation-locked GUI, test Stop and close. Older installed executables
and desktop shortcuts do not include these changes.

Use a short disposable ASCII Notepad document (4096 characters maximum).
For editing requests, Capture also reads the focused Notepad text and selection
in memory, including offscreen text. Live literal dictation requires a supported
Notepad control. Try Type: hello or Write numbers 1 to 5, one per line.
Append " passed" preserves the leading space and requires the caret at the end.
Append " passed" to "example.txt" also checks for the exact English Notepad title.
Supported editing requests capture just the Notepad editor control in memory.
Other tasks may capture the primary display as described below.
Replace draft with final requires the entire document to contain only draft.
Review Ctrl+A and the replacement separately. Each step needs fresh capture and
approval. Simulating a step leaves the editor and executed history unchanged.
Live verified edits check text and selection again before and after input.
If verification fails, inspect the document for partial changes before retrying.
New task clears editing progress. Other actions require manual outcome checks.

## Windows quick start for the previous packaged release

1. On Windows 10/11 x64, run the **StarkSetup.exe** you built or received. It installs
   into `%LOCALAPPDATA%\Programs\Stark-0.2` and adds **Stark 0.2 (simulation)** to Start.
   It does not overwrite an existing installation. The build is unsigned. Respect
   Windows policy and only install binaries from a trusted source.
2. Install Ollama and run `ollama pull qwen2.5vl:3b` once if the model is absent.
   Start Ollama on loopback. For offline use set `$env:OLLAMA_NO_CLOUD="1"` before
   `ollama serve`. In Settings, **Start local Ollama** supports the default per-user
   install and the previous FreeDesktopAgent runtime. Do not start a second service.
3. Open the simulation shortcut. **Settings > Check setup** checks for PyAutoGUI,
   local vision model metadata and the desktop speech engine. It does not record audio.
4. Put a disposable blank Notepad document behind Stark. Enter `Type: hello`, click
   **Capture & propose**, check the target title, then **Simulate step**. Nothing
   should appear in Notepad. To exercise vision, try `Enter the word hello in the
   focused blank editor`. The model can make mistakes.
5. **Speak** records up to 15 seconds using the installed offline Windows desktop
   recognizer. Choose **Finish** to append a transcript or **Stop** to discard.
   Review the text before capture. If Windows denies access, use text input.
6. **Stop** discards the proposal. Press Esc in Stark, or hold Esc during capture or
   execution while the window is hidden. An already-started atomic input cannot be
   undone. **New task** clears task history and the visible log.

The Start menu shortcut always passes `--simulate-only`. For a separately authorized
live session the normal executable starts in dry run and prompts on mode change.
The mode cannot change while planning or reviewing. Live input remains experimental.
To uninstall, close Stark and remove only the versioned folder and its matching
shortcut. Ollama, model weights and earlier installations are separate.

## Build or run from source

From the repository root in PowerShell with 64-bit python.org Python 3.10+ including
Tcl/Tk and the Windows .NET Framework 4.x compiler available:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\build-speech.cmd
.\.venv\Scripts\python app.py --simulate-only
# Optional packaging, from a clean build directory
.\build.cmd
```

The installer is written to `dist\StarkSetup.exe`. No paid APIs are needed. Initial
dependency and model downloads require a connection. The packaged speech backend uses
Windows System.Speech. For the optional **source-only** Whisper backend, install
`faster-whisper numpy sounddevice` into the same virtual environment and set
`LOCAL_ASSISTANT_WHISPER_MODEL` to a local CTranslate2 directory. The model is reused
in memory with CPU int8 and local-only loading.

## How proposals work

The default path captures the primary display in memory and crops to the foreground
window rectangle. Overlapping content can appear in the crop. Clear sensitive windows
first. Turning off cropping sends a scaled primary-screen image for broader context.
The longest dimensions are bounded to 896 by 672. The default model must be listed
by the loopback service at `/api/tags` and support schema-constrained `/api/chat`.
Ordinary local responses use the existing validator and coordinate remapping. Explicit
`Type: ...` requests and simple new-line, range or append instructions use a bounded
local dictation parser instead of inference. This path assumes an editable target and
checks supported Notepad edits as described above. No screenshot or action proposal is cached for reuse.

Each capture is explicit. Review the title and proposed step. Before live execution
Stark checks the foreground handle, process, bounds and a coarse visual fingerprint,
plus pointer ownership for pointer actions. This can miss subtle changes or reject
animated windows. The next capture uses only the current task's executed history.
Simulated steps do not change the screen or count as executed history. Alt+Tab is
available as an individually approved hotkey for window navigation.

Each task is limited to 16 steps (model responses still limited to 8 actions), and the model is prompted for one next action
per screenshot. After an action runs, every remaining suggestion from that screenshot is
invalidated; the same task stays in the input and the user explicitly requests a fresh
   capture before the next proposal. Supported actions include straight-line mouse drags
   between two in-screen coordinates and hotkeys with 1-3 `ctrl`/`alt`/`shift` modifiers
   followed by one named key or ASCII letter/digit (at most four keys total; Windows-key
   hotkeys are excluded). Each drag/hotkey is one proposal and requires its own approval.
   Action types/fields, screen coordinates, ASCII text, named keys, hotkey combinations,
   and scroll range are strictly validated; invalid model output fails closed. Drag
   movement uses a short fixed duration and attempts to release the mouse button in a
   `finally` block on failure or stop. PyAutoGUI's corner fail-safe remains enabled.
Requests use a direct HTTP connection (without proxy handling or redirects); the URL must
use plain HTTP and `localhost`, `127.0.0.1`, or `::1`. `localhost` is connected to through
`127.0.0.1` to avoid trusting arbitrary DNS resolution. The configurable timeout is a
wall-clock request deadline. Screen contents may contain adversarial instructions; the
prompt treats visible text as untrusted data, and model suggestions are never trusted
without review and per-action consent.

## Tests

Run the suite from the virtual environment. Pillow enables the image test. Safety paths are mocked and the protocol
test uses a temporary HTTP server bound to `127.0.0.1`. No outside network, real desktop
actions or model weights are required for the core tests.

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

## Privacy and limitations

Screen capture and model inference are local, but a screenshot is still disclosed to
whatever process is listening at the configured loopback port. Use only a service and model
you trust. The app does not verify that the local server is Ollama; it only enforces the
loopback URL and expected response schema. Localhost software running under another user
or process may be able to access that service.

The model can misunderstand the task or screen. Approval helps prevent unintended actions
but does not guarantee safety; inspect every action and keep Dry run enabled until
comfortable. Stop prevents future actions, but cannot undo an action already in progress.
Screen dimensions and click targets may change after capture. Text entry is ASCII-only;
line breaks should be separate approved `enter` key actions. Complex applications,
Unicode text, Windows-key shortcuts, and recovery from application dialogs are not
supported. A hotkey is a short atomic action and cannot be interrupted between key events.
Voice capture is opt-in and local; no audio is uploaded.
On Windows, the app records the foreground window handle while hidden for capture and
verifies/restores that window before sending approved input. If the captured window no
longer exists or Windows refuses to focus it, the action fails closed. The assistant is
hidden during the short capture/action phase, so its on-screen Stop button is temporarily
unavailable; PyAutoGUI's mouse-corner fail-safe remains active during actual input, and
Stop is available again when the assistant restores.

## Practical comparison benchmark

`benchmarks/tasks.csv` provides five repeatable, benign Notepad tasks and explicit success
criteria. Use the same Windows machine, Notepad version, task order, model/runtime where
possible, starting state, and three or more trials per task for this app and Skydive. Start
the app's timer at the explicit capture click; its local activity log reports proposal
latency and duration of each approved action. Record total completion time with a stopwatch,
whether the stated success criterion was met, action approvals/rejections, invalid
proposals, and stop/recovery events in a local copy of the CSV (no data is sent anywhere).
Compare median proposal latency, median completion time, and success rate per task; include
all trials and note model/hardware differences. Keep per-action approval enabled in both
systems. Do not claim a speed or effectiveness advantage until measurements support it.

## Windows validation and reproducible measurements

See [the measured results](benchmarks/WINDOWS.md) for environment, failure cases and
scope. With Ollama ready, run these from the project root. Only synthetic images and
benchmark tasks are used. No real clicks, typing, approvals or microphone are involved.

```powershell
.\.venv\Scripts\python benchmark.py --vision-only
.\.venv\Scripts\python benchmark.py
```

## Evaluation plan versus Skydive

No speed or success advantage is claimed. Use the task set and protocol above, report
per-task results, medians and variability, and note differences in model, hardware, and
approval workflow. Test only benign tasks in disposable applications and do not disable
the approval gate for the comparison.
