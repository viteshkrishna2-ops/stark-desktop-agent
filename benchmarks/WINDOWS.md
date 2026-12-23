# Stark 0.2 | Windows test report

23 December 2026 • Windows 11 x64 build 26300 • 12 logical processors • 15.6 GiB
system memory • Intel UHD and NVIDIA RTX 2050 • 1920 × 1080 primary display • Python
3.14.2 • Ollama qwen2.5vl:3b Q4_K_M (3.2 GB).

## What worked on this machine

- The original 20 tests passed. The expanded 37-test suite passed, including malformed
  actions, consent, stale messages, voice cancellation, loopback HTTP and screen geometry.
- A live source-build Tk session targeted a new blank Notepad test document. Two
  independent runs proposed the requested word `hello` through Ollama in 4.44 and 4.62 s,
  and proposed `Local test` through literal dictation in 0.35 and 0.33 s. These are
  capture-to-proposal times for **different requests**. The crop was 428 × 541.
  The simulated approvals never called the desktop executor. The file remained empty.
- Windows desktop speech transcribed a synthetic WAV as “Open a new document”.
  No microphone or Whisper weights were used.
- A per-user install and locked launch succeeded. The installed GUI reported the
  driver, Ollama model and offline speech engine ready. One sample seven seconds
  after launch showed 52.6 MiB working set and 0.44 CPU seconds for Stark alone.
  The packaged helper also transcribed the synthetic WAV.

## Paired local simulation

Each configuration ran the five repository tasks in order, three times. A synthetic
editor was rendered again for each step. Success requires an exact final document.
The simulator handles text, Enter and Ctrl+A, rejects other actions, and stops on a
wrong prefix. It updates a virtual document only. No user desktop input occurs.

| Task | Vision only, exact | Stark default, exact | Vision median s | Default median s |
|---|---:|---:|---:|---:|
| T1 Literal phrase | 3/3 | 3/3 | 2.119 | 0.028 |
| T2 Two lines | 0/3 | 3/3 | 1.930 | 0.083 |
| T3 Replace one word | 0/3 | 0/3 | 1.556 | 1.530 |
| T4 Five numbered lines | 0/3 | 0/3 | 1.878 | 0.027 |
| T5 Append a word | 0/3 | 3/3 | 2.357 | 0.025 |
| Exact final document | 3/15 (20%) | 9/15 (60%) | | |

Times measure **completion or termination** including synthetic rendering and
planning. T1 was the only task that succeeded in both configurations. T3 proposed F2,
which the simulator cannot execute. T4 would require nine approvals, so Stark refused
it before execution. A fast refusal is a failure. T5 checks the final string only.
The grammar was developed with these tasks visible. These are regression results,
not an independent generalization test. Model-only runs preceded default runs.

| Resource over 15 trials | Vision only | Stark default |
|---|---:|---:|
| Cumulative process CPU seconds | 173.53 | 28.22 |
| Highest sampled summed working set, MiB | 1,584 | 1,578 |

The sampler tracks Python and existing ollama.exe and llama-server.exe processes at
trial boundaries and every 250 ms. It includes background work in those processes,
may miss short spikes and excludes GPU memory and interactive GUI overhead. Model
weights stayed resident. There is no convincing RAM improvement. The CPU reduction
mostly reflects skipped inference, including the early limit refusal.

Run `python benchmark.py --vision-only` and then `python benchmark.py` in the prepared
virtual environment. Raw traces are omitted from this clean public snapshot; regenerate them with the commands above.
Human review time and OS input are excluded.

## What remains unverified

OpenAI Skydive was registered on the same machine. No comparable local, simulated
Skydive run was made. Real input was outside the approved test scope. There is no
measured advantage over Skydive. A future authorized comparison should use identical
disposable documents, at least three repeats per task, alternating app order,
independent final-content checks and separate timing for user approval and model
work. Report completion, errors, partial edits, CPU time, peak memory and model
settings for each program.

Actual mouse and keyboard input, live window navigation, live post-action recovery,
microphone quality, offline behavior with networking physically disconnected, and
installation on a clean second PC remain untested. The coarse visual check does
not prove that the previous action achieved its goal.

## Verified editing worktree on Windows

Run python benchmark.py --extended for the editing traces.
The five original tasks completed exactly 15/15 times. Seven additional
author-designed cases completed 18/21 times. E7 requested a change in a
two-word buffer with duplicate words and failed closed three times. Overall
33/36. Successful trials had median summed planning and frame preparation
time 0.040 s and median end-to-end simulation time 0.044 s. Timings exclude
human approval, native readback and desktop input. These trials supply
synthetic text and selection to the deterministic planner. They are neither
blind evaluation nor evidence of vision or Skydive performance.

## Navigation preview

Run python benchmark_navigation.py from the branch root for local results.
Six scripted scenarios each ran 100 times with an in-memory desktop, including
multiline input, a window switch, a delayed edit confirmation and an unchanged
edit requiring a new review. First-review timing includes parsing and preparation.
Total simulated timing includes that first review and all mocked steps.
These are microseconds of Python logic only. No real app startup, user approval
time, Win32 focus change, real typing, screen capture or inference is measured.
No comparison with another assistant was performed.
