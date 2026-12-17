# Spoken commands

STT interprets the recognized English words. Speak editing commands separately, with a short pause on each side. If the model already produced a symbol, check the inserted text before repeating the command.

## Modes

- **Disabled** keeps the words as text. Other enabled cleanup rules still run.
- **Explicit prefix** requires the configured prefix for each command, including each punctuation mark in a sequence. The default is **Computer**.
- **Natural** accepts the prefix and selected unprefixed formatting instructions. For reliability, use the prefix whenever a word might also be a noun. For example, “the waiting period has ended” and “he points to the next line” stay prose. Common noun contexts and quoted text block many automatic matches. Standalone formatting phrases are especially likely to activate. The parser cannot infer intent from sound.

Say **Computer literal new paragraph** as a separate utterance to insert “new paragraph”. The escape preserves the following words, bypassing case and filler processing. A final model period is dropped. Use Verbatim when reading many commands or when literal punctuation matters. To change the activation mode, prefix, literal escape, editing or individual commands, choose Custom in Text Cleanup and open Spoken Commands. The list is searchable.

## Formatting reference

| Say after the prefix | Result |
| --- | --- |
| period, full stop | . |
| comma | , |
| question mark | ? |
| exclamation point, exclamation mark | ! |
| colon, semicolon | : or ; |
| apostrophe, hyphen | ' or - |
| dash, em dash | — |
| ellipsis | ... |
| open quote, open quotation marks | “ |
| close quote, close quotation marks | ” |
| open single quote, close single quote | ‘ or ’ |
| open parenthesis, open parentheses | ( |
| close parenthesis, close parentheses | ) |
| open bracket, close bracket | [ or ] |
| new line, next line | One newline |
| new paragraph, next paragraph, blank line | Two newlines |
| capitalize next word | Capitalize the first letter |
| all caps next word | Uppercase one word |

For example, “Computer open quote hello Computer close quote” produces “Hello”. In Clean Dictation, try “She looks at him comma then turns away period”. Expect “She looks at him, then turns away.” Optional typography can change the generated quote and ellipsis styles.

For ambiguous punctuation such as an inline hyphen or colon use the prefix. STT can join an unchanged previous segment such as “Computer new” with “paragraph” at the anchor. It can also remember a pending case instruction until the next phrase. Arbitrary splits, missed words and natural commands inside long quotes may need manual correction. A conflicting existing punctuation mark takes priority.

## Editing reference

Editing requires the prefix by default in both enabled modes. Only Natural mode can waive this in Custom. Keep the requirement when dictating ordinary conversation. Each request must match a whole result. The private reading test never executes edits. No command can run a script, operate files or send a message.

| Say as one utterance | Scope |
| --- | --- |
| Computer scratch that | Remove the last intact dictated insertion at the anchor. |
| Computer undo that | Undo the latest dictation edit if the Qt revision is unchanged. |
| Computer redo that | Redo a spoken undo with no intervening changes. |
| Computer delete last word | Delete the last dictated word with attached punctuation and its separator. |
| Computer delete last sentence | Delete the last identifiable dictated sentence at the anchor. |
| Computer delete last paragraph | Delete the last identifiable dictated paragraph at the anchor. |
| Computer select last word | Select the last word, excluding punctuation. |
| Computer select last sentence | Select the last identifiable sentence. |
| Computer select last paragraph | Select the last identifiable paragraph. |
| Computer copy everything | Put the whole document on the desktop clipboard. Clipboard managers may keep copies. |
| Computer pause dictation | Pause capture and drain. Resume manually with F10. |
| Computer stop dictation | Finish capture and pending work. |

Targets are limited to verified dictation in the current session. A manual boundary, changed range or uncertain start can prevent an operation. Use the normal editor for other text. Undo and redo use Ctrl+Z and Ctrl+Shift+Z. Selection does not move the dictation anchor. Voice control requires recognition time and can fail. Use F9 or F10 for immediate control.

## Manual reading test

Use an unsaved blank test document. Choose Clean Dictation and explicitly choose the intended microphone. Start with F9. Pause after each numbered step for a result.

1. “Um, Jeffrey walks toward the door period”
2. “I had had enough period”
3. “New paragraph”
4. “Open quote where are you going question mark close quote”
5. “She looks at him comma then turns away period”
6. “This is the phrase to remove.” Then separately, “Computer scratch that.”
7. “Well, I don't know what happened.”
8. “Computer pause dictation.” Wait for Paused, then press F10.
9. “We came home just before midnight.” Stop with F9 immediately after “midnight”.

Check the hesitation, retained “had had”, paragraph, quotation and question mark, comma, removal of only the temporary phrase, dialogue, visible state and final word. Review the original and use Undo. Repeat separately on USB-C and built-in input. Run the [Stage 2 physical checklist](stage_2_report.md#physical-acceptance-before-regular-use) for disconnection and playback. The private reading test compares a provided reference without changing your document.
