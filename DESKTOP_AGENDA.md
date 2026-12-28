# Desktop agenda integration notes

Independent additive patch for 9a308820871173860120df7f5c76e8d54eafac6d.
Apply either before or after the reading patch. No existing files change.
The launcher routes mixed disposable Notepad and window requests to explicit review.
Calculator stays outside this new path pending a verified launch witness.

## Portable checks

Run python -B -m unittest tests.test_desktop_agenda from the checkout.
The tests use synthetic windows, scripted model responses and the real editor
and Calculator postcondition logic. They do not measure model understanding,
voice recognition or Windows input reliability.

## Windows verification and future adapter requirements

1. Implement a trusted fresh-launch witness for window_tasks.Native. Capture
   only eligible app identities before launch. Require a new verified target
   with a matching launch event, process birth and window identity, including
   the hosted Calculator process. Refuse reuse, dialogs, multiple candidates
   and ambiguous ownership. Never substitute a predicate that always succeeds.
2. Construct one fresh agenda_adapter.DesktopAdapter per proposal. Supply
   NativeCalculator only after validating the helper is present and tested.
   The menu requires explicit app names. It can combine one short user-quoted
   disposable note and one literal integer expression with window operations.
   Only approved code may register adapters. Unsupported goals stay in review.
3. Create desktop_agenda.Review(goal, adapter, stop) on a worker. Local Ollama
   receives the goal and option labels only. It returns indices. Stop prevents
   execution, though a pending HTTP call can take up to its socket timeout.
   Show preview.goal and every numbered action.label verbatim, including
   literal, target and order. Label Notepad as a new disposable text file.
   Never auto-approve inferred plans. Cancelling or editing discards the review.
4. Only after explicit approval pass that exact preview to review.run with
   approved=True and a progress callback (verified_count, total, next_label).
   Keep Stop live. Show Report.verified and Report.status. A report covers
   reviewed steps only. It cannot establish that the model understood the
   full goal. Never replay or resume an uncertain step automatically.
5. Test full Windows suite, genuine local model proposals, denial and Stop,
   existing and new Calculator windows, modal/focus loss and a disposable
   mixed task via the launcher. Keep new targets disabled until verified.
