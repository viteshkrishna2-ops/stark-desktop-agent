# Stark for Windows | Local preview

**Open a site directly.** Type or say “Open Chrome and open web WhatsApp”,
“Open WhatsApp Web in Chrome”, “Open Chrome”, or “Open public Python docs”.
Check the destination and choose **Open Chrome**. Voice listening ends before
review. Stark uses a temporary Google Chrome window from Program Files and
checks the executable and landing URL. It does not inspect page text, sign
in, read messages or attach to your personal tabs. Close the temporary
window when finished. Quitting Stark closes it too. Browser tasks beyond
opening a site still need a separate review.


**Start here.** Double-click **Start-Stark-Unified.cmd** in this folder.
The desktop shortcut **Stark** opens this same launcher. Open it first.
Keep one copy running. The console can be
minimized. The **Quick Bar** opens with the mic off. Type a goal and
press Enter or select the microphone to expand the JARVIS HUD. Drag the
bar by its edge to save its position locally. **Ctrl+,** or **Ctrl+M**
opens Settings, also available from the gear on the expanded HUD.
Wait for the Quick Bar to show which shortcuts Windows accepted. **Esc** or
**×** on the Quick Bar stops and hides it. **Ctrl+Shift+J** brings it back.
Minimizing the expanded HUD keeps the keys active. Closing the HUD or console
quits Stark and releases the keys. Double-click Stark again after quitting
or restarting Windows. The shortcuts cannot launch a stopped process.

If a key says **unavailable**, press **Ctrl+,** for the Windows status.
Use the visible Stop button if K is unavailable. If J is unavailable,
dismissing the Quick Bar opens Settings instead of hiding Stark. Check for
another running copy or a conflicting shortcut, then reopen Stark.

- **Ctrl+Shift+J** brings the overlay forward. **Ctrl+Shift+K** requests Stop
  even while another app has focus. **Esc** stops when Stark has focus.
  If a shortcut is unavailable, use Alt+Tab and the visible Stop button.
  Topmost windows are intended for the normal Windows desktop, including
  borderless apps. Exclusive full-screen and protected desktops can block
  them. No shortcuts bypass Windows security.
- **Plan** or Enter shows the proposed scope. **Run reviewed task** executes
  eligible desktop tasks once with fresh checks and a 90-second limit.
  Check both the request and scope. **Continue to review** opens the
  step-by-step alternative in preview mode. Stop cannot undo completed
  actions. An in-flight operation may finish. Inspect an uncertain result
  before retrying. Use **New task** to return to the launcher.
- **Talk to Stark** starts a local conversation after consent. **Scope &
  permissions** in Settings lets you review specific windows or a public
  page for one session. Wake listening is off by default.
- **Talk 60s** requires local Whisper and explicit permission each time.
  Up to five turns, each up to 12 seconds, can start in one minute.
  Wait for **Listening locally** before speaking. Try **Calculator two times two**,
  **Now three times four**, **What was the result?**, then **Stop**.
  The microphone reopens after verified results, including result recall.
  Speech during listening can trigger a supported launch or calculation.
  Silence, an error, hiding the window, expiry or Stop ends the session.
  Site searches leave Talk for review. During transcription and execution
  the mic is off. Use Ctrl+Shift+K or the visible Stop button then.
- **Speak once** asks once per five-minute session. Press it for each task, say
  **Open Calculator** and pause for 1.2 seconds with Whisper. **Finish** ends capture early.
  Stop revokes consent. Dictation has separate consent. Check the transcript. Simple Calculator, Notepad and
  Character Map launches start after two seconds. Stop or edit to cancel.
  Multi-step window tasks still require the explicit **Stark run ... confirm**
  phrase. **Dictate** only fills the task field for editing. No background
  listening is enabled. Use Stop or its keyboard shortcut after recording.

## Have a local voice conversation

Use the existing Stark launcher. For a fresh source installation, run
`build-speech.cmd` and `build-control.cmd` and configure local Whisper.
Speech output uses an installed Windows desktop voice. Rebuild with
`build-speech.cmd` when upgrading. Wake and interruption detection need
the Windows English (US) desktop recognizer. Local Whisper handles app
and browser commands. Both `en-IN` and `en_IN` select English transcription
through `LOCAL_ASSISTANT_WHISPER_LANGUAGE`.

### Check your microphone

For conversation, press the Quick Bar mic or **Talk to Stark**. Wait for
**Listening** before each turn. Try “Hi Stark”, “How are you?”, “What is seven
into six?”, “Double that”, then “Stop”. **Dictate** fills the task field.
**Speak once** uses separate single-task permissions.

For general questions, turn on **Settings → General questions with local
Ollama** before starting the conversation. Approve the new scope. Two recent
question and answer pairs are available to the local model until the session
ends. A model reply cannot run a command.

“Open Calculator” in conversation offers a separate review. Say “Review
launch” on the next turn to end listening and see the plan, or “Stop” to
cancel. Opening the app still requires manual approval.

Choose **Settings → Scope & permissions → Mic check → Start mic check**. Leave the
keyboard and pointer alone. Stay quiet for two seconds, say **Hey Stark**
once when prompted, then wait for the prompt to say **What is seven into
six?** The result shows the speech level above room noise and separate
wake and command checks. No task runs. If it misses, move the microphone
closer, lower the level if clipped, or use a headset and retry.

On success Stark keeps only the noise threshold and a choice between two
local wake grammars until you close the launcher. The second grammar is
tried only if the first misses your calibration phrase. Stark writes no
microphone audio or test transcripts to disk. Use the same default Windows
input for command capture and speech recognition. Recheck after changing it.

If the input changes during a session, Stark stops and asks you to review
the new default. Open **Windows Settings → System → Sound → Input** to
choose it. Check **Privacy & security → Microphone** for desktop app access.
Mic check shows the input name, capture rate, speech level above room noise
and separate wake and command results. If you see a dropped-frame warning,
pause busy audio apps and repeat the entire request. If Stark cannot
detect a pause, check for fan noise or move closer and rerun Mic check.

The default microphone opens at 16 kHz mono. If its driver rejects that
rate, Stark tries 48 and 44.1 kHz on the same input and converts in RAM
using PyAV. An unavailable input or interrupted stream stops the turn.

### Try a hands-free session

On the first mic press, review the options in the HUD. **Cancel** keeps
the microphone off. **Allow once** starts one session. **Remember & start**
saves approval for that exact local voice configuration in
`%LOCALAPPDATA%\Stark\voice-consent.json`. It contains the format version,
consent flag and three local options. Each new session still needs a mic
press. A change to wake listening, interruption listening or local chat
needs fresh approval. **Settings → Forget voice consent** removes it.
Choosing a window, site or tab always requires a fresh one-session approval.
The voice review expires after 90 seconds. Separate task reviews still apply.

1. Select **Settings → Scope & permissions**. For answers only, leave window titles blank
   and select **No browser**. You can enter up to three exact open window
   titles separated by a vertical bar. For example, use **System Information**
   with **Isolated Edge** and **https://docs.python.org/3/**.
2. Optionally enable **Wait for “Hey Stark” offline**. Select **Review and
   start** and check the requested scope, then **Allow once**. Nothing starts listening by default.
   Say **Hey Stark** by itself. Wait for “Yes?” and the orange listening
   indicator. Without wake mode, listening starts after the initial prompt.
3. Try **Show me the sound device in System Information**, then **What about
   the disk drives?** Next try **Open Tutorial in a new tab**, **Switch to the
   first tab**, **What was the result?**, and **Stop**. Pause for Stark's
   answer and wait for the listening indicator between turns.

Stark speaks verified outcomes and gives progress cues for longer actions.
Try **What is seven into six?**, **Double that**, **Now add five**, **Tell
me once again**, or **Recap**. In private Edge try **Go back to the previous
tab** after opening a new tab. Stark remembers the last eight results in RAM.
Common short requests for time, arithmetic follow-ups, recall and Stop can
use a restricted offline recognizer during the pause after speech. Resuming
speech discards the prediction. No app or browser action uses this shortcut.
**Forget everything** clears the conversation without changing permissions.
Stop ends current access and clears session memory. It keeps a saved
local voice preference until you revoke it. The session lasts at most
five minutes or twenty requests. Each command has a twelve-second recording
window. Silence or **Go to sleep** returns to the wake phrase when enabled,
and otherwise ends the conversation.

**General questions with local Ollama** is optional. It may start the
installed loopback server and uses the existing local model for brief
informational replies. It receives the question and up to two recent
question-answer pairs. No browser text, control inventory or task history
is supplied to the model. Replies may be wrong and cannot run actions.

### Voice permissions and interruption

The microphone is normally off during replies. To try interruption, use
headphones and enable **Listen for interruptions during replies** before
review. Ask **What can you do?** During the orange **Interrupt** indicator,
say **Stark, listen** or **Hey Stark** by itself. Wait for **Listening**,
then give a fresh command. Only the interruption phrase is recognized
during speech. A step already in progress can finish. **Stark, stop** or
**Stop** ends the session. Use the hotkey for immediate cancellation.
The opening prompt and local decoding do not listen for interruptions.
Speaker echo and nearby voices can cause false detections.

Use only trusted, non-sensitive apps and public pages. Anyone in earshot
can hear replies and trigger approved actions. The wake phrase does not
authenticate a speaker. Keep Stark visible. Minimizing ends the session.
Keyboard or pointer input during active turns ends control. During wake
standby, normal desktop input can continue. Use **Ctrl+Shift+K** or **End
session** at any time, including during speech and decoding. Spoken Stop
works when listening for a command. Inspect any action already in progress.

Voice can show or hide supported display options, select views and focus
search fields in the approved windows. Private Edge can follow exact routine
links on its approved site and switch between tabs it owns. For an existing
public tab, choose **Shared tab**, pair via the extension, return to Stark
and approve the exact URL. Only read, find and scroll are permitted there.
Switching away or reloading invalidates the observed page. No typing,
submission, payment or messaging is authorized by these voice permissions.
Use the separate review workflows for tasks beyond this scope.

On an idle desktop, `python check_overlay.py` checks typing, focus, consent,
relaunch, revocation and Stop using temporary settings and simulated audio.
`python check_session.py` checks wake detection,
arithmetic, memory, speech and Stop. Add `--live` for a new System Information
window and public Python documentation in isolated Edge. The checks use
synthesized input and render speech to memory to avoid using the microphone
or playing sound. Leave any existing System Information window closed for
the live check. Add `--interrupt` to include calibration, real-time command
playback into the recognizer, an interrupted reply and Stop during speech.
Use `python check_voice_turns.py` for a silent calibration, wake rejection and
latency check. With PowerShell 7 on PATH and the corresponding voices installed,
try `python check_voice_turns.py "Microsoft Heera" "Microsoft Ravi"` and
`python check_session.py --live --interrupt --voice "Microsoft Ravi"`.
Rendered timings exclude speaker playback and room acoustics.

## Find sources without naming a website

Try **Speak once**, or type “Research what a solar eclipse is and
save a short report called Eclipse notes.” Another example is “Find
public sources about what causes coral bleaching and write a brief
called Reef stress.”

1. **Approve public search** sends the displayed topic to English
   Wikipedia's public index. The request identifies the public Stark
   project. It excludes the transcript, output name, local files and
   browser session. Check the topic for personal details before approval.
2. **Approve public research** reviews up to four exact page addresses
   ranked locally from article and external links. Stark reads them in
   order in isolated, script-free Edge sessions until two sites have
   matching statements. It skips inaccessible pages within this list.
   No forms, shared tabs, redirect following or extra searches are allowed.
3. **Recheck and save** revisits only the two cited pages. A changed
   passage, heading, destination or section anchor blocks the save.
   Stark creates a new Word report, verifies the bytes and reads back
   its contents. Ask “Show me the sources” or “What did you find?”
   to check the local file again.

This first version handles one short public topic and a new filename.
The index has limited coverage. Two websites can rely on the same
underlying source. Read the excerpts in context before relying on them.
If there are fewer than two matches, no report is saved. You can still
name two specific sites below. Each approval expires after 90 seconds.
Stop cancels remaining work, including a pending result from the index.
It cannot recall a request already sent.

Run **python -B check_discovery.py** on Windows for review, Stop,
fallback and stale citation checks. Add **--public** for live reading,
synthesized speech through local Whisper and temporary Word reports.
The tests supply approvals programmatically.

## Compare websites in a Word report

Use **Speak once** or type a request. For example, try one of these.

- “Compare third party modules on Python overview and Python tutorial and save as Python modules.”
- “Using Python overview and Python tutorial, compare standard library and write a Word report named Libraries.”
- “Create a Word report called Example domains comparing documentation and service from https://www.iana.org/help/example-domains and https://example.com/”

Choose **Approve public research** after checking the addresses, topics
and destination. Each of two or three public HTTPS hosts gets its own
isolated Edge session. No shared tabs or forms are used. The voice names
**Python overview**, **Python tutorial**, **Python glossary**, **IANA** and
**example dot com** resolve to specific pages shown before approval.
Use exact public addresses for other sites. Redirects, queries, private
addresses and sign-in pages are unsupported.

For each of up to three topics, Stark looks for a matching label or an
excerpt containing the topic words on every site. It can follow a matching
same-host topic link and use local Ollama to choose between observed
passages. Missing evidence stops the comparison. The preview shows
the excerpts and flags possible disagreements in figures or negative
wording. Check context, units, dates and source independence yourself.
Matching text or figures cannot establish the truth of a claim.

**Recheck and save** repeats the visits and checks the exact URLs,
headings, excerpts and available section anchors. A changed reference
cancels the save. Stark creates a new .docx in **Stark Notes** with a
title, topic headings, tables and numbered references. Each number jumps
to a full URL inside the file. URLs are plain text so Stark can reopen
the report with its offline reader. Word installation is optional.
Stark compares the saved bytes and reads back the document text.

Ask “What about third party modules?”, “Do the sources agree?” or
“Show me the sources” to recheck the saved file locally. The five-minute
read permission expires on Stop. To change the most recent comparison
in this launcher session, give the revision a different name.

- “Add standard library and save as Python libraries.”
- “Keep only standard library and save as Library notes.”
- “Refresh the report and save as Updated notes.”

You can also **remove** one named topic if at least one remains.
Every revision requires both approvals, revisits the same sites and
checks the original before reading the sites and again before writing.
It never edits the old document. Stop cancels remaining work, though
an in-progress file operation can finish. Check the file before retrying.

Run **python -B check_comparison.py** on Windows for the launcher and
dynamic conflict, changed citation, revision and Stop checks. Add
**--public** to exercise the public sites and local Whisper with
synthesized speech. The tests supply approvals and use temporary files.

## Research a public website and save a sourced text report

Use **Speak once** or type a complete request in the main task field.
Try one of these requests.

- “Using Python documentation glossary, look up iterator and iterable and
  save the findings as Study notes.”
- “Create a brief called Language notes about function and argument from
  the Python docs glossary.”
- “Research how the break statement works and what the continue statement
  does on https://docs.python.org/3/tutorial/controlflow.html and save
  the findings as Loop notes then open it in Notepad.”

1. Check the site, requested facts, destination and optional Notepad launch.
   Choose **Approve public research**. Stark uses a fresh isolated Edge
   session. It can follow a named document link and up to three exact
   same-host topic links. It never submits a form or uses a shared tab.
2. Read the scrollable preview. Each topic has a short source excerpt and
   a numbered URL. Where available, glossary links include the term anchor.
   Local Ollama can select among relevant numbered passages when the text
   is ambiguous. Only observed text is saved. Check that the passage answers
   the question. Missing evidence pauses the task.
3. Choose **Recheck and save** or **Recheck, save and open**. Stark opens
   fresh public pages to confirm the links and passages. It checks the
   destination directory, creates a new UTF-8 text file in **Stark Notes**
   and compares its bytes with the preview. It refuses to overwrite.
   An optional Notepad check verifies the application, window title and
   displayed text without typing or moving focus to read the editor.

Use **Speak once** again to ask “What about the iterator?”, “Which sources
did you use?”, “Where did you save it?” or “What did you find?”. These
questions recheck the exact saved file. They do not fetch the site again.
If a long topic sounds slightly different, Stark can suggest one close
match. Check the proposed topic and approve before seeing an answer.
The save review grants local follow-up reads for five minutes. After that
or after Stop, approve another read. “Open the report in Notepad” always
requires review. The report context is local to this launcher session.

The workflow supports one public HTTPS site, one to three non-sensitive
topics and a simple new filename. It samples rendered paragraphs, list
items, definitions and table rows. It does not provide unrestricted web
search or independent fact checking. Each approval expires after 90 seconds.
Stop cancels remaining work. Check any file already created or app already
launched before retrying.

Run `python -B check_research.py` for offline Windows tests with two source
pages, file and source changes, and interruptions. Add `--public` for live
Python documentation, local Ollama and synthesized speech through Whisper.
The test supplies reviews programmatically and uses temporary output folders.

## Choose a document and work with its contents

Press **Ctrl+O** while the Stark task field is active, or use **Speak once**
and say **Could you find the deadline in the selected file?** Choose one
local TXT, MD, DOCX or PDF in the Windows dialog. Cancel to abandon the
selection. Stark checks metadata and shows the full path before reading
the document. Check the path and operation, then choose **Run reviewed task**.
This also works with **Read this file**, **Summarize the file I choose** and
**Read this PDF using OCR**. No folder scan or spoken path is needed.

After a verified read, try **What about the venue?** or **Find budget in it**.
These search for literal text in the same file. **This file** or **the selected
file** requests a fresh selection. Read the exact search term in the review.
Each follow-up requires approval. Try one of the following after a result.

- **Save that as meeting notes** creates a reviewed UTF-8 file in Stark Notes.
- **Put that in Notepad** opens a new unsaved copy of the cited result and
  verifies it in the editor. Use **Save that as meeting notes** to save the
  verified excerpt. Subsequent hand edits in Notepad are outside that result.
  The native draft verifier supports short ASCII text only.

Stark rechecks the source before copying or saving. The original stays
unchanged. Only the filename and cited text go into the new note. The
picker accepts ordinary local filenames, including spaces and parentheses,
on a fixed drive. Network paths, links, reparse points, online-only files,
unsupported or sensitive names and paths over 259 characters are refused.
The format and size limits below also apply to picked files.

PDF follow-ups can reuse the last extraction in memory for up to 90 seconds
after rechecking file identity, bytes and OCR mode. Stop clears the page
cache. No text index, document history or new background service is created.

## Natural spoken commands

Try **Could you subtract five from twenty?**, **What is twenty-three times
four?**, **Multiply twelve by seven** or **Add twenty and sixteen**. The
same strict parser handles typed and spoken arithmetic. It accepts two
positive integers from 1 to 999 with addition, subtraction or multiplication.
After voice consent, supported calculations and simple launches still
use the existing countdown. Check the interpreted expression before it runs.

Try **Open Notepad and type Workshop starts Friday** with Speak once.
Stark turns a short dictated line into a quoted draft for manual review.
Check the exact words and punctuation before approving. Type quotes yourself
when using the task field. File access, copying and typing require review.

## Live browser tasks

Open **Stark** from the same desktop shortcut. Choose **Browser** or type or say
**Browser on Python docs, open Tutorial in a new tab then scroll down then
find Whetting Your Appetite then switch to tab 1**. Review the URL and goal
before choosing **Connect**. A blank goal offers a page inspection.

### Isolated Edge

The default live mode starts a fresh Edge context. It uses the existing
browser dependencies from `requirements-browser.txt`. The browser is visible
during normal use. Test pages and examples include the following.

| Start page | Task |
| --- | --- |
| https://docs.python.org/3/ | Search for dataclasses then find Data Classes |
| https://docs.python.org/3/ | Take me to the reference for the standard library then find The Python Standard Library |
| https://www.selenium.dev/selenium/web/dynamic.html | Click Reveal a new input then type "Stark demo" into revealed |

Stark observes controls again after every action. It resolves visible labels
locally and requires a unique target or equivalent link destination. Try
“Go to Tutorial” or “Take me to the reference for the standard library”.
Reordered names can yield a local suggestion when at least two meaningful
words match one destination. “Help me explore the library” also resolves
locally when there is one matching link such as “Library reference”.
Topic requests produce a suggestion for individual review. For
free-form requests, local Ollama can choose from up to eight observed options.
It receives only the current clause and numbered labels. The model cannot
generate scripts, selectors, destinations, form values or evidence. Use
**find** to verify expected text in the rendered document.

For a longer task, try “Browser on Python docs, I would like to explore the
library, once there, open Text Processing Services in another tab, then
check that the page mentions Common string operations, after that scroll
down a bit and return to my first tab then verify the page contains The
Python Standard Library”. Review the library suggestion, then approve the
remaining routine steps if the observed target is correct.

### Local model selection

Qwen (`qwen2.5vl:3b`) remains the default. To try Bonsai, install it once
with `ollama pull bonsai-2:9b` in a compatible Ollama installation.
In the launcher’s advanced controls next to **Start Ollama**, click
**Model · Qwen**. Check **Next start · Bonsai**, quit Stark and reopen
the same shortcut. Click again to switch back to Qwen on the next start.
Stark stores only the model tag in `%LOCALAPPDATA%\Stark\model.txt`.
Changing it does not start a download, enable warm-up or switch a live task.
If a model is missing, install it yourself or switch back and restart.

Bonsai uses local chat with thinking disabled. Stark reads final answers only
and rejects tool calls and incomplete replies. Image and page text remain
untrusted. Review proposals before acting. A larger parameter count does
not guarantee more accurate answers or faster responses on your computer.

### Optional Ollama warm-up

Use **Ollama warm-up** on the main launcher to switch between **Off** (the
default) and **On**. Stark saves this preference under
`%LOCALAPPDATA%\Stark\browser-warmup.txt`. Off keeps model use on demand.
On requests one background preload when enabled, at launch and after you
choose **Start Ollama**. It uses an empty request to the existing loopback
server. It never downloads a model or sends task or page data to warm up.

The launcher shows the outcome. Warm-up skips a busy CPU (50% or more),
battery power, insufficient available RAM (model file size plus 1 GiB),
an unavailable server or model, and any already resident model. For a
skipped check you can switch Off and On to try again. The initial request
asks Ollama to hold the model for three minutes. Normal use can extend
that time. Off and Stop cancel pending work. A load already sent may finish.
Stark never forcibly unloads a model that another app might be using.

Use **Open [link label] in a new tab**, then use the numbered tab picker to
review a switch. The picker lists up to five tabs created by this task.
**Fill [label] with "[value]"** works on an empty text field or textarea.
Stark verifies the value separately. **Search for [phrase]** requires a
visible, simple GET search form with a single query name. A separate prompt
shows the exact request before sending it. Reaching a search URL verifies
navigation only. Check an excerpt to verify a specific result.

Only use trusted public pages. Same-site scripts can run and react to input.
In isolated Edge, JavaScript files with no query or one simple version
parameter use a direct HTTPS GET to the same host with no cookies or
redirects. Each file is limited to 8 MiB
in transit and 16 MiB decoded. Eligible cacheable scripts can stay in
memory for up to a minute during that session.
The private context permits GET requests to the reviewed HTTPS host, blocks
redirects, other hosts, WebSockets and service workers, and rejects unexpected
popups and downloads. Some sites depend on these features. Embedded frames,
logins, complex forms, file uploads and arbitrary JavaScript are outside this
mode. The observer samples the first 1,200 candidate controls and 1,500
text elements. It does not treat a missing sample as proof of absence.

### Approving a task

**Approve step** runs a single reviewed action. When **Approve browsing…**
is available, check the site, remaining instructions and permitted actions
in the confirmation. One approval covers consecutive routine steps in
this task for up to two minutes. This includes inspection, text checks and
scrolling. In isolated Edge it also includes switching private tabs and
following exact, unambiguous same-host document links. For approved batches
Stark uses the observed URL directly and skips the link's click handler.

The grant ends on completion, an error, a task edit, Stop or a step needing
individual review. A button, typed value, public search, partial match or
inferred suggestion needs its own review. The next routine group needs a
fresh grant. Stark checks the tab and document before each action, waits
for delayed controls and never replays an uncertain action. If you switch
away and back, observe again before approving another action.

If an exact named link is replaced before dispatch, Stark can recheck it
twice per session. Each recovery samples up to four times within 0.9 seconds
and requires two consecutive identical observations on the same document.
Only an unchanged label, destination and control description can continue
under an existing routine grant. A different safe URL needs a fresh
individual review. Ambiguous controls, changed tabs and unsafe targets
pause the task. This recovery never applies to a shared tab, form field,
button, search or action already sent.

### Share one existing tab

1. Choose **Browser → Share existing tab → Extension folder**. In Edge or
   Chrome, open Manage extensions, enable Developer mode, choose **Load
   unpacked**, and select that **stark_tab** folder. This is a one-time
   manual setup. Keep the folder in place. Reload the extension after updates.
2. Open a trusted public HTTPS page without query parameters. Enter a task
   in Stark and choose **Connect**. Copy the one-time code within 90 seconds.
3. Click the Stark extension on the exact tab, check its address, paste the
   code and choose **Share this tab**. Keep that tab selected while working.
   Only inspection, text checks and scrolling can share one approval here.
   To change tabs, stop and share the next one explicitly.

This opt-in mode uses the browser's activeTab and scripting permissions and
an ephemeral local connection on 127.0.0.1. The extension checks the original
tab ID, active state and site on each request. It does not enumerate other
tabs, activate another tab, read cookies or open a debugging port. Sharing
provides the page title and URL, control descriptions, eligible links,
field occupancy and requested text matches to Stark. Existing field text
is not returned. The local model is disabled in this mode.

The shared page keeps its normal browser session and network access.
Avoid private or authenticated tabs. The site can react to field edits,
clicks and navigation immediately. Detaching leaves that tab open.

### Review, recovery and Stop

Recognized sensitive controls such as Send, Submit, Buy and Pay require
manual review directly on the site. Stark leaves them untouched. Ordinary
actions also require approval. Check the site, target and exact values
because a site may disguise a consequential action.

Individual step reviews expire after 60 seconds and are single-use. Sessions last up to
10 minutes or 12 attempts. **Observe again** refreshes a stale target. If
an action is uncertain, inspect the page and use **Review edited task**
to continue from its actual state. Stark never retries an uncertain click
or submission automatically. **Stop**, Esc or Ctrl+Shift+K invalidates the
remaining plan and closes private Edge or disconnects sharing. An in-flight
operation can finish. Completed actions cannot be undone.

Run `python -B check_live_browser.py` in Stark's Windows environment for
the offline launcher, stale-control, cancellation, tab and recovery checks.
Adding `--public` also opens the public demo and documentation in isolated
headless Edge and sends the fixed query **dataclasses**. These tests provide
the reviews programmatically. They never attach to a personal browser.

For a real speech pipeline check, run `python -B check_voice_browser.py`
on Windows with local Whisper. The check feeds synthesized audio into
**Speak once**, supplies test approvals and verifies two live Python
documentation tasks in headless Edge. It never opens the microphone.

Run `python -B benchmark_live_plan.py --measure --fallback` with the local
Ollama server running to time two runs per goal in fresh Edge sessions.
The first two pairs use local label and topic matching. The last pair
exercises Ollama. For a cold model measurement check that the first model
request starts `unloaded`. To measure preloading, wait for natural expiry
and repeat with `--warmup`. This requests one resource-checked preload
without changing the launcher preference. Neither run evicts a model.

The benchmark reports seconds to plan after opening the page, to reach a
proposal including startup, and to verify the destination text. It samples
Ollama process working sets and CPU time about every 400 ms. CPU percentage
is the share of total logical CPU capacity used by those processes.
Working sets can include shared pages. Other Ollama activity and system
load can affect these measurements.

## Find text on a public website

Use **Speak once** or type a request and press Enter. For example, try
**On www.python.org open About then find programming** or
**Find programming on www.python.org**. Spoken domains can use “dot”.
You can also say **Check Python for programming**, **Look up classes in Python docs**
or **Find Python on Wikipedia**. Known destinations include the Python website,
Python documentation, English Wikipedia, MDN and W3C. These searches cover
sampled text on the specified page only. After a search, **What about community?**
keeps the last page and optional link. Each new search requires review.

Review the exact host, optional link label and search phrase. Choose **Run
reviewed task** to allow the page requests. Stop cancels remaining steps.

Stark uses a separate, temporary Edge context. It reads one HTTPS page and
optionally one unambiguous same-host link, then matches text locally. No
query or form is submitted. The site still sees the page requests. The
search samples up to 300 text elements with up to 360 characters each.
A missing match does not mean the phrase is absent. Redirects, scripts,
sign-in, sensitive paths, forms and ambiguous links are unsupported.

Say **Now find community there** to review a fresh search using the same
starting URL and link. **What was the result?** recalls the last matched
excerpt in this launcher session without revisiting the site.

## Desktop goals

With the app already open, describe the result in **Speak once** or type it
and press Enter. Use the exact window title. Examples for two Windows utilities
are below.

- **Could you show me my sound devices in System Information?**
- **Take me to the network adapter in System Information.**
- **Where can I see my disk drives in System Information?**
- **In System Information, show me the graphics hardware then get Character Map ready for a symbol search.**

Check the titles, processes, desired outcomes and permitted changes. Choose
**Control reviewed windows** to grant one task. Only then does Stark inspect
the controls in each approved window. It chooses one matching control at a
time, checks its identity again, verifies the resulting state and looks at
the updated window before continuing. The result lists verified steps.
Use **Ctrl+Shift+J** to return or ask **What was the result?**

The local planner matches English labels, a small set of synonyms and
category relationships. It can navigate tabs and trees, reveal or hide
supported display options, focus a search field or prepare a quoted value
in a blank filter. For example, **Show me the report totals in Viewer**
can find the Reports tab and Include totals checkbox when those controls
exist. **Prepare the filter with "North" on the Reports tab in Viewer**
verifies the field value. Apps may filter immediately. Stark doesn't press
Enter, submit a form, or certify the contents of resulting rows. A request
for a device opens its selected view. It doesn't extract device data.

Use up to three goals linked by **then**. One review covers at most five
steps per goal and ten overall. A missing or ambiguous control, denied
focus, user input or Stop ends the task. Review partial changes before
trying again. Screens without usable Windows accessibility labels need
manual control. The explicit commands below remain available.

**In Viewer, check Show labels then verify Show labels enabled** can
use an unnamed display checkbox when native help and Windows OCR inside
the control agree. The role, process, group, bounds and toggle state
must be verifiable. Only a final read-only check in the same window may
follow this fallback. Rebuild with `build-control.cmd` after updating.

The separate screenshot planner supports a read-only preview such as
**Only propose typing the name of the enabled layer as text.** Use only
with a non-sensitive screen. Run `build-scan.cmd` after updating. Windows
OCR looks for two to eight aligned rows with simple one-word names and
enabled/disabled or active/inactive statuses. The local model gets only
numbered states. Stark checks its choice against the OCR result before
displaying a suggestion. Check the original for recognition errors.
The preview cannot type or click and is not a Quick Bar command.

### Local speech timing

After speech begins, Stark can load the configured local Whisper model
while recording. During a quiet tail it can start one provisional decode.
It still waits for the full end-of-speech check. Resumed speech discards
the preview and the full recording is decoded. Stop discards the result.
The model, four-beam search, voice activity filter and confidence checks
remain local. Speed depends on available CPU and memory.

## Control open native windows

Use the same Stark shortcut and **Plan** or **Speak once**. On a fresh
source checkout run `build-control.cmd` once on 64-bit Windows with .NET
Framework and the Windows Runtime metadata installed. No cloud model or
account is needed. Keep each target restored and use its exact window title
and visible English labels. Try these with the corresponding apps open.

- **In Character Map, check Advanced view then verify Search for then uncheck Advanced view**
- **In System Information, select Display under Components then collapse Components**
- Combine them with **then in System Information, ...** for one reviewed task.

Review each title, executable, process ID, label and text value, then choose
**Control reviewed windows**. Only grant access in trusted, non-sensitive
apps. One approval covers up to ten requested steps in three named windows.
Approval expires after 90 seconds. Execution has a separate 90-second cap.
There is no control between tasks. The overlay steps back while the target
is active. Press **Ctrl+Shift+J** to bring Stark back and see the outcome.
**What was the result?** recalls a fully verified run.

Each step observes the foreground window using Windows UI Automation.
Stark skips satisfied goals, checks for delayed controls and rechecks a
changed target before acting. It can select a tab or list item, check or
uncheck a box, expand or collapse a tree item, focus a field, or fill a
blank field with a short quoted value. **Check Include totals on the Reports
tab** opens that tab only if needed. **Select Display under Components**
restricts selection to the named branch. **Type "North" into Filter** uses
targeted character input for supported native edits and an accessibility
value operation otherwise. **Click Next then verify Details ready** requires
a navigation button and a new accessibility label. If a verification label
is missing, Stark can read the approved window's client image in memory
using local Windows OCR. OCR cannot authorize clicks. No screenshot is saved.

Move the mouse, press a key or change focus to take over. **Ctrl+Shift+K**
requests Stop. Check for partial changes, including partial text. Stark
does not retry an uncertain write or undo a completed action. A missing
control, changed title, modal dialog or Windows focus denial can end a task.
Use the existing Browser flow for websites. Leave account actions, sending,
submission, payment and sensitive changes to manual review. An unfamiliar
app may give even an ordinary control unexpected effects. This feature
does not understand arbitrary goals, draw on canvases or bypass exclusive
full-screen, elevated or protected windows.

On an idle desktop run `check-control.cmd` to build and test two disposable
native windows. This opt-in check activates Stark, uses a normal full-screen
window and moves the pointer slightly to test takeover. It requires local
English OCR support.

## Calculator follow-ups

Say **Calculator 2 into 2**, then use **Speak once** again and say
**What was the result?** or **Now 3 times 4**. Only an exact integer
expression is supported. Each calculation requires a new blank Standard
Calculator process. A reused window, focus loss, unexpected nested window or
unconfirmed control stops execution. Check partial results before retrying.

## Mixed desktop review

For a new disposable note and a window change, try **Put "Workshop" in Notepad and maximize it**.
Start local Ollama first. Check the inferred steps, exact text and order before choosing
**Run reviewed task**. Only the new disposable document and Character Map or Paint processes
launched for the task are eligible for this combined planner. A verified step count
covers the listed steps. Check that they match your request. Stop prevents later steps.
Calculator remains on its separate guarded path.

For compound reading, include a starting HTTPS URL and choose **Run reading goal**
in the browser review. Stark can return separate source excerpts for multiple topics.
These are keyword matches. Review the quoted text before relying on an answer.
Dynamic drafts are offline test fixtures only.

## Tasks to try

**Open Notepad and type "Stark test" then open Calculator**
Choose Run reviewed task. Stark launches a fresh blank test document,
verifies the editor and typed text, then checks Calculator. It creates an
empty marker file under build. The text is left unsaved. Windows may
retain unsaved tabs. The one-review mode accepts one short, non-sensitive
quoted note and at most one launch of each supported app.

**Open Character Map then open Paint then minimize Paint then restore Paint**

Use Plan and review the steps. Microsoft Paint (also MS Paint) requires a
registered Store package and explicit review. Voice Run cannot automatically
launch it. Stark checks each new Paint and Character Map process, executable,
window class and popup state before managing it. Drawing and saving are unsupported.

Window management also supports Calculator and a disposable Notepad window.
Up to seven explicit launch, minimize, maximize, restore or focus operations
are allowed. Restore requests the normal window size. Only verified targets
from this run are eligible. Some apps may reuse an existing window.

**Find "Weekdays" across https://pages.invalid/index https://pages.invalid/library**
Choose Continue to review. Keep online off for these fixtures. Turn off
Plan only, choose Run lookup and check the list. One approval covers up
to four exact pages in order, stopping at the first match or after 90
seconds. For a public page use an exact HTTPS URL with a path or final slash,
no query, and explicitly enable online access. Only use trusted public
reading pages. Plan only still requests the first page after approval.
No account access, external form submission or file download is supported.

**Expand Southbound then open garden and type "fern" in the plant filter https://pages.invalid/rail https://pages.invalid/garden**
This offline example uses local Ollama. Start it from the launcher if needed.
Choose Continue to review, turn off Plan only, review pages and approve
individual actions. Model suggestions can be wrong. Only exact eligible
lookups and bounded scrolling have group approval in the static reader.

## Setup

The configured Windows workspace uses the existing virtual environment,
Edge, Playwright and local Ollama with qwen2.5vl:3b. A fresh setup needs
a .venv with requirements-browser.txt and build-speech.cmd for the Windows
speech helper. A local Whisper folder can also be configured below. There is
no paid model or cloud speech dependency. The optional **Install-UnifiedShortcut.ps1**
creates or updates the single **Stark** desktop shortcut. Close Stark before updating.

For a local lookup without Ollama, try **Find "Southbound" on https://pages.invalid/rail**.
Stark samples the first 300 headings, paragraphs, list items, table rows, definitions,
summaries and captions per reviewed page, up to 360 characters each. It displays up
to three matching lines with the URL. A miss is inconclusive. In step mode each additional page
requires its own approval. The static reader strips styling and scripts, so results
can differ from the original site.

To review a browser result for a new local note, try this one-line task:

    Find "Weekdays" across https://pages.invalid/index https://pages.invalid/library then copy it into a new Notepad document

Keep online off for this example. Turn off Plan only and choose Run lookup.
After checking the URL and exact line, choose Run transfer. One confirmation
covers opening one blank Notepad test document and typing only that line within
45 seconds. Stop cancels the remaining work. Approve step retains individual
review. Reject any private or suspicious text.
Stop cancels remaining work. Nothing is submitted or saved by Stark. Windows
Notepad may retain unsaved tabs. A blank marker file remains in build.

This path accepts one distinct short ASCII result on the first matching page.
It normalizes whitespace and refuses ambiguous, risky or unsupported lines.
Filters cannot identify every private detail. Page content is never parsed as a
command. The source must stay unchanged and the review expires after two
minutes. A partial or uncertain desktop action requires manual inspection.
The hidden launcher check uses real offline Edge and an in-memory editor.

For an interactive test use **Start-Stark-Unified.cmd --disposable**. It prepares
a Notepad and Calculator task. Use Run reviewed task or Continue to review.
For individual approvals, uncheck Dry run and confirm
live mode before selecting Review next step. If already reviewing a simulation,
press Stop first. Check and approve each action. The test creates an empty
Stark-blank-*.txt under build for document identity. It does not save typed text.
Console timings run from each approval to its result, excluding human review.

Start-Stark-Unified.cmd --check uses hidden windows, a simulated desktop,
mock voice and consent, installed local Ollama and headless offline Edge.
Run benchmark_unified.py for six desktop planning cases without execution.
The older launchers below retain independent behavior.


## Model-driven web planner (local development)

Run Start-Stark-Web.cmd in stark-web-planner. Use requirements-browser.txt
and the installed Edge and Ollama qwen2.5vl:3b. This worktree can reuse the
sibling stark-browser/build/browser_deps installation. Start local Ollama
only if the server is not running. No paid API or cloud inference is used.

The prefilled task uses two local HTML fixtures. Review pages asks for initial
permission to launch a temporary private context and read the first page.
Plan only prevents executing the suggested controls. To test the full example
turn Plan only off before Review pages. Inspect the URL and approve each step.
A verified action triggers another local planning pass. Replan discards old
proposals and checks the page again. Stop disables online mode, revokes further
actions and requests closure of the private context. A browser operation or
model call already underway may take time to return. No personal browser profile
is attached. The original practice and desktop launchers remain separate.

Optional online mode was tested on the Python.org home and Downloads pages only. Supply
one to four trusted public HTTPS page URLs, including a path or trailing slash.
The first address is opened after review. Other approved pages are available
as individually reviewed new tabs. Do not enter private data or use sign-in,
transactional or action-triggering links. The host receives a GET request
when a page is fetched. Redirects, query strings, scripts, styles, subresources,
form submissions, downloads and popups are blocked or unsupported. Static
content can differ from a regular session. Unsupported actions require a
separate manual decision outside this tool. No real account actions are supported.

The model sees a limited text extract, completed steps and locally generated
choices. It can suggest opening an approved link, selecting an existing managed
tab, expanding a details section, scrolling, or filling an empty standalone
search control with one quoted literal from the user. No submission is sent.
All browser actions are rechecked against the current page. In addition to exact read-only lookups, optional
group approval is available for up to three fixed 500-pixel scrolls in the same direction
on the same tab within 30 seconds. It cannot extend to model-proposed clicks
or typing. Sessions expire after ten minutes or 12 attempts. Model completion
is advisory. Check the result before relying on it.

See benchmarks/WEB.md for local evaluation and limitations.

## Local browser preview

For a prefilled, browser-only demonstration run Start-Browser-Preview.cmd.
Uncheck Dry run and confirm, choose Review next step, then approve the private
Edge launch. Choose Review practice task to inspect the remaining seven actions
and confirm once, or approve individually. Stop ends the private session.
No local model, microphone or desktop screenshots are used for this demo.
Run check_browser_ui.py for a hidden Tk integration check with simulated
confirmation answers and headless Edge. For mixed workflows run Start-Stark.cmd in stark-browser. The Windows preview expects installed
Edge in Program Files (x86) and Playwright from requirements-browser.txt.
The development copy can also load Playwright from build/browser_deps.
The private practice session uses a new temporary browser context with offline
routing to two local pages. No personal browser tabs, external sites, accounts,
submissions, credentials, downloads or saved notes are supported.

Example request:

    Open browser then type "Shopping list" then click Preview then scroll down then open Guide tab then type "Milk" then switch to Notes tab then scroll up

Dry run is default. In live mode separately approve launching the isolated
browser. Review each operation individually, or choose Review practice task
after browser launch to inspect a single-use list in a native dialog. No is
the default. Only Notes and Guide operations are eligible, up to eight steps
within 90 seconds. Approved text choices are Hello, Local test, Shopping list,
Milk and Bread. Other text needs individual review. Stop revokes remaining
operations and closes the private browser. An action already underway might
finish. Reject, New task or changing the request can also close that session.
After an error, inspect the state before retrying. No desktop operations,
arbitrary URL, model output or page instructions can use a practice grant.
Mixed workflows such as Open browser then open Calculator then switch to Notes tab
remain per-step only. Cross-app focus and visible Edge need further live testing.

Run python check_browser.py to exercise only a fresh headless practice context.
It tests the execution engine with a synthetic test grant. It never interacts
with a personal browser session or desktop approval dialog.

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
capture the display. The new workflow has only been tested with simulated
actions. Windows versions that use an unsupported app host may fail identity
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


## Improve local voice recognition

The built-in Windows dictation engine is a fallback and can misrecognize accents.
For an optional accuracy-focused offline backend, use the
[SYSTRAN/Whisper Small multilingual CTranslate2 model](https://huggingface.co/Systran/faster-whisper-small).
Its model files total about 486 MB, plus Python dependencies. Download the
model deliberately during setup; Stark never downloads model files at runtime.

Install the optional `faster-whisper`, `numpy`, and `sounddevice` packages
in the Python environment used by `Start-Stark-Unified.cmd`. Place the model
files (including `config.json`, `model.bin`, `tokenizer.json`) under
`%LOCALAPPDATA%/Stark/models/whisper-small`, or set
`LOCAL_ASSISTANT_WHISPER_MODEL` to an existing local model directory.
A complete default directory enables Whisper automatically; otherwise Windows
speech remains the fallback. An explicitly configured incomplete model fails
closed. Set `LOCAL_ASSISTANT_WHISPER_LANGUAGE=en` for English commands (default),
`te` for Telugu, or `auto` for language detection with a multilingual model.

Whisper uses CPU INT8, a four-beam decode, silence filtering and no previous-task
conditioning, with rejection of low-confidence segments. This may improve short
spoken commands at a small latency cost; actual accuracy depends on the
speaker, microphone, model and hardware and must be tested with that user.
No audio leaves the machine. Microphone activation still requires deliberate
user consent. Cancel discards the whole transcription, not a partial command.

Verification for this source change: 10 new mocked speech-backend tests, the
existing audio-cancel test, and the rest of the platform-independent suite.
Actual Windows microphone accuracy and inference latency must be verified on
the target machine after setup.


### Reading goals and session follow-ups (preview)

The unified launcher remembers the previous goal and verified Calculator result
in memory for the current Stark session. Say “retry it” for an eligible
calculation or a task that never ran, or ask “what was the result?” after a
verified result. A failed or partly completed non-calculation task is not
automatically replayed. Follow-ups outside the spoken execution scope enter
normal review instead of granting new authority.

For a general public reading goal, give the starting HTTPS address, open the
web review, select online pages and disable Plan only, then use **Run reading
goal**. One approval permits up to eight read-only steps and four pages for
90 seconds in an isolated session. The model can choose observed same-host
links, scroll, expand sections, or select observed evidence. No dynamic
scripts, authentication, forms, sending, external hosts or file downloads.
The displayed excerpt is evidence from the page, not a guarantee that the
entire goal was solved. Normal per-step review remains available.

## Create a new local text file

Open Stark and type or dictate a task. Choose **Plan** and check the full
path and exact text before pressing **Create reviewed file** within 90 seconds.

- Create a new text note "Bring the timetable" and save it as Friday.txt
- Write a note saying Plan the demo and save it as demo dot text
- On python.org find programming and save as research.txt
- After a verified site search or Calculator answer, say **Save that as summary.txt**.

For website tasks, review the public page access first. Stark shows the matched
excerpt and source before asking to create the file. A follow-up uses the last
verified result without another fetch. Spoken requests still require file review.

Files are UTF-8 in **Stark Notes** beside the launcher. Use a simple name of up to
48 letters, digits, spaces, underscores or hyphens starting with a letter or digit.
Stark shows the .txt extension if omitted. Other folders, replacement, append and
sensitive content are unsupported. Stop cannot undo an in-flight write. An interrupted
file may be empty or incomplete. Check the reported path before retrying.

## Read a rendered public page

Try **Render docs.python.org/3/ and find Python**. Review the page address and
press **Run reviewed task**. Then try **Save that as reading.txt** to review the
exact source and excerpt. A follow-up like **Now find tutorial there** requires
a fresh review. No personal tabs, browser cookies or signed-in profiles are used.

The opt-in Render mode takes one public HTTPS HTML snapshot and runs its inline
scripts offline in a new sandboxed Edge session. Search happens locally. For a
single disclosure, use **Render gallery.invalid then expand Hours then find
opening hours**. For a link, use **Render gallery.invalid then follow Visit to
gallery.invalid/visit/ then find opening hours**. These gallery examples use
test-only addresses. Substitute a real page and its exact visible label. A link
must match both the reviewed same-host URL and label before a second GET.

Only plain UTF-8 HTML up to 1.5 MB is supported. Redirects, authentication,
downloads and form submission are unsupported. External scripts, live data
requests and stylesheets are blocked. Text may differ from the connected site.
Stop prevents subsequent steps but cannot retract an already issued request.

## Extend a note in a new Notepad draft

For a fresh checkout, run **check-draft.cmd** once with Stark closed. The command
builds the read-only UI Automation verifier with Windows .NET Framework and
checks it on a hidden native Edit control. No microphone or app input is needed.

1. Create a note saying Workshop and save it as original.txt
2. Append Room B to my last note in Notepad
3. Save that as revised.txt

Review each task. Step 2 uses the last successful save in this running session.
Stark shows the source name and combined text. It opens a new scratch document,
copies the in-memory version, appends one line, then checks the control, caret
and exact text. Keep the new Notepad document focused until this completes.
The source file is never reopened. Step 3 saves the last verified snapshot,
excluding any manual edits after verification. Use a new filename.

Only short non-sensitive ASCII drafts are supported. The action requires an
English Notepad title and a compatible UI Automation text provider. Stop or
a failed check can leave a partial draft. Inspect it before retrying. Scratch
documents use the build folder. Automated tests cover native Edit controls and
the hidden launcher. A foreground Notepad run is still needed on each target build.

## Read one file in Stark Notes

For a command with a filename, use its exact name and case in the **Stark Notes** folder beside
the launcher. Supported files include UTF-8 .txt or .md up to 32 KiB, simple .docx up to 2 MiB and text-layer .pdf up to 4 MiB.
Stark checks metadata for the named file while planning. Review the full path
before running. No folder search or reading other files is needed.

- Find deadline in Agenda.docx
- Summarize Agenda.docx then save as outline.txt
- Read Brief.txt
- Find deadline in Brief.txt
- Now find venue in it
- Save that as venue.txt
- Summarize Brief.txt and save as highlights.txt
- Summarize my last note

Read previews three nonblank lines. Find returns up to three literal line
matches, ignoring case. Summaries select up to three original lines with
line numbers, so details can be omitted. Check the exact excerpts. Summaries
are limited to 60 nonblank lines and 4500 characters. Up to three lines
are returned directly. If at least three distinct facts have explicit labels
such as Deadline, Decision, Venue or Budget, Stark can select three locally
and marks the result **labeled facts**. Other longer inputs require local
Ollama. The local model can propose line numbers only. Longer matching lines
include character ranges around the match.
If needed, Stark reserves one slot for an explicit deadline or decision.

Use short, non-sensitive source lines. Results must fit the 650-character
note limit. Sensitive or instruction-like text can be refused. After reviewing
a new output path and its content, Stark checks the source again before saving.
A changed, linked, unavailable or ambiguous file requires a fresh plan.
Existing files are never replaced.

### Word documents

Stark reads the main body including table paragraphs in document order.
P4 means the fourth paragraph, counting blank paragraphs. For long passages,
P4[11-180] gives the inclusive character range starting at 1. Inline tabs
and breaks become spaces. Headers, footers, comments, images and layout are
outside the result. Page numbers are unavailable. Image-only files need OCR.

Word limits are 96 package parts, 8 MiB total expanded size, 2 MiB per part,
1000 paragraphs and 64000 characters. For a longer summary input Stark
samples up to 60 short paragraphs and reports the sample size. Use Find
to locate specific wording across all supported paragraphs.

Word does not need to be installed. No archive files are unpacked to disk.
Encrypted documents, macros, external relationships, tracked changes, fields
and some complex templates are rejected.

### Text-layer PDF files

Choose a PDF with **Ctrl+O** or put a named file in **Stark Notes**. Try **Find deadline in Brief.pdf**,
**Now find venue in it** or **Summarize Brief.pdf then save as summary.txt**.
Check the reviewed source, excerpts and destination. For a fresh checkout install
the pinned requirements in Stark's Python environment. PDF support uses pypdf 7.4.2.

A separate Python process receives only the reviewed bytes through a pipe.
The Windows reader limits input to 4 MiB, 32 pages, 16000 extracted characters
per page and 64000 overall, with a 256 MiB process memory cap and a 10-second
worker timeout. No viewer or document actions are launched. Encrypted files,
forms, attachments, action links and complex or damaged files may be refused.

**p2 L1** means page two, first extracted line. Reading order and line breaks
can differ from the printed layout. Long excerpts include character ranges.
Large summaries use a labeled sample. Pages without extracted text are flagged.
For an image-only PDF, explicitly request local OCR as below.

### Optional offline English OCR

Try **Find deadline in Scan.pdf using OCR** or **Read Scan.pdf using OCR**.
Then **Save that as highlights.txt**. Check the recognized words against the
original before approving. OCR page and line numbers refer to recognized text.
Recognition can be wrong, especially for handwriting or complex layouts.

Only image-only PDFs up to three pages are supported. The ordinary PDF
checks run first. No text-layer replacement or mixed-page OCR. Windows
renders pages at up to 1600 pixels per side. The separate helper has a
384 MiB process memory cap and ten-second timeout. Unreadable pages stop
the task. No image files are written or uploaded.

For a fresh x64 Windows checkout, run **build-scan.cmd** with Stark closed.
The helper uses the existing Windows PDF renderer and English OCR language
support (US or UK). If unavailable, ordinary text-layer reading still works.
