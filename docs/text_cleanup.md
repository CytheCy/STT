# Text cleanup and review

The input is the recognized phrase after Stage 2 assigns overlap words. Full raw output remains available for comparison. Processing never sends text or audio to a service. Preview and review use plain text.

## Order and policies

1. Save the phrase, segment ID and available recognition metadata. Protect likely Markdown and technical spans, including code, links, addresses and paths. Protection can conservatively skip the entire phrase.
2. Parse the unchanged words once. A literal escape bypasses further cleanup. Editing instructions must occupy the entire phrase. Formatting is rendered before whitespace cleanup so generated quotes protect dialogue and line breaks survive. No later deletion can turn words into an editing command.
3. Normalize horizontal spaces. Apply token-aware filler settings, then check repetitions. Quotes suppress speech deletion. Reconcile punctuation spacing and boundary duplicates.
4. Capitalize sentence starts and first-person I, suggest possible questions and apply selected typography.
5. Separate the phrase from adjacent text, retaining the caret before any added trailing separator. An untouched explicit formatting prefix split over two segments can be completed as a single formatting request. Previous manual text stays outside the change.
6. For eligible dictation, apply [vocabulary](vocabulary_matching.md) to the joined surface text once. This ordering protects internal capitalization, digits and punctuation. A vocabulary entry cannot recover a filler already removed or override an editing request. An unchanged adjacent dictated tail can participate in a phrase. The raw worker output remains available.

| Rule | Clean default | Effect |
| --- | --- | --- |
| `format` | Auto | Render permitted spoken formatting instructions. Literal and editing switches are separate. |
| `space` | Auto | Trim and collapse ordinary spaces, preserving paragraph breaks. |
| `filler` | Auto by entry | Remove isolated um, umm, ummm, uh, uhh, uhhh, erm and errr, tidying adjacent separators. |
| `repeat` | Auto | Collapse adjacent “the the” before a word. A long measured separation downgrades to review. |
| `echo` | Suggest | Flag other repeated words and short phrases up to four words. Skip common intentional forms. Across segments, suppress flags on forced overlap and long gaps. |
| `punct` | Auto | Fix spaces around common punctuation, parentheses, contractions and quotes. Keep existing boundary marks on conflict. |
| `case` | Auto | Uppercase simple lowercase starts and standalone i. Avoid lowercasing and skip mixed case, identifiers, initials and familiar abbreviations. |
| `question` | Suggest | Flag a possible final question mark after common question openings. |
| `type` | Off | Optional quotation, apostrophe, em dash and ellipsis styles. |
| `join` | Always | Insert spaces only where needed beside existing text. |

Off skips a rule. Suggest records a proposed change without applying it. Auto performs eligible changes. Ambiguous repeats and inferred questions have no Auto choice. Independent categories run once in order. Some transformations group multiple edits by a single rule. Offsets are local to that rule's input. Reprocessing literal output as a new utterance can reinterpret commands. Do not feed edited documents back through the parser.

In Custom, add, edit or remove expressions in the table. The limit is 256 distinct entries of up to 64 characters. Set a row to Off, Suggest or Auto. The category limits the row's automation. Optional suggestions include like, you know, I mean, basically, actually, literally, well, so, kind of, sort of, right, okay, anyway, I guess, I suppose and you see. These often carry meaning. Test changes in Preview before enabling removal.

## Reviewing a phrase

Open **Review dictation** or press Ctrl+Shift+R. Select a phrase to see the raw model result, text after overlap reconciliation, insertion and individual changes. Select a change to revert it or disable its rule. A disabled built-in rule stays disabled across built-ins until reset. Custom keeps its own settings. Restore phrase uses the reconciled original with boundary spaces so forced overlap words are not reintroduced.

A restore is an undoable replacement. If another change depends on the selected change or the underlying text has been edited, STT can refuse restoration. Keep your edit or inspect the comparison and copy just the needed words. Undo and redo remain available in the editor. Starting a new dictation session, replacing the document or quitting clears review. Turning off review in Custom retains only the latest working entry for editing and split commands.

Vocabulary changes include a dictionary and reason. In review select a row, choose a vocabulary action and click **Apply action**. Accept and Reject apply to suggestions. Edit / move, Disabled and Suggest affect future dictation. Revert change reverses one automatic replacement. A subsequent manual change can invalidate the entire phrase.

## Limits

Short local context cannot identify every name, quotation, abbreviation, missing sentence break or intentional hesitation. Long quotations may exceed the context. Rules leave many missing commas and uncertain questions alone. No punctuation is inferred solely from a pause or conjunction. The standalone cleanup preview stops before vocabulary. Use Vocabulary → Test for dictionary rules. See [measurements](cleanup_benchmarks.md).
