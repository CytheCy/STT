# Personal vocabulary

STT can remember how to write a word the recognizer often gets wrong. It processes English text locally after recognition. It never retrains Parakeet or sends a manuscript to a service.

## Teach a correction

1. Select a mistaken dictated phrase, for example “pie side six”. Type “PySide6” directly over it and press **Ctrl+Shift+L**. Alternatively use **Remember This Correction** on the selection before typing.
2. Verify the recognized and preferred text. Add variants one per line. Pick Personal or a project. If the source is uncertain, fill it in yourself. An empty source means the preferred spelling itself is the lookup form.
3. Choose **Suggest** for review, **Auto** for automatic insertion, **Context** to require restrictions or **Disabled** to keep an inactive rule. Test an example before saving. When starting from a verified selection, uncheck the option to correct the selection if you only want future use.
4. Save. New results use the approved rule when eligible. Review with **Ctrl+Shift+R**. Select an applied correction to revert it or a suggestion to accept it. Use the action selector and **Apply action** to remember, accept, reject, edit, move, disable or change a rule to Suggest. Review is limited to the last 100 phrases of the current or most recent session. Ctrl+Z and Ctrl+Shift+Z remain editor actions.

Select a short, unique spoken expression with review enabled for automatic source identification. It may be unavailable after a paste, an ambiguous selection, a command, a second edit, or a session change. Enter the pair explicitly in those cases. No edit alone creates a permanent entry.

## Organize projects

Open the book button, Ctrl+Shift+V, the editor context menu or Settings → General. The toolbar arrow enables several dictionaries at once. Personal is permanent and starts empty. On **Dictionaries**, choose Dictionary → New to create a project. Pick one dictionary before renaming, duplicating, enabling, assigning priority, restricting it to a folder or deleting it. A duplicate starts off. Higher priority wins. A folder restriction requires a saved document in that folder or a descendant. The association stays on this computer and never triggers a scan.

Search includes forms, spelling, category and notes. Sort by column header and use Ctrl or Shift to select rows. **Selected** provides copy, move, duplicate, behavior changes and deletion. Edit a single entry to change all its fields. Bulk edits and dictionary deletion first save a rollback profile. **Check conflicts** lists potential problems across the catalog. **Test** previews the matching layer for the current document and profile using the first 4,096 characters of supplied surface text. It shows eligible and missing context, conflicts and final output. It does not run cleanup commands. Use [matching guidance](vocabulary_matching.md) before choosing Auto.

## Optional learning

Turn on **Offer repeated typed corrections** in Learning. The initial threshold is three, adjustable from two to twenty. Detection considers ordinary key input directly replacing a verified dictated selection of up to five words and 64 UTF-16 units. A pause or finishing key ends capture. The candidate replacement must be one short word or identifier. Multiword replacements can be remembered explicitly. Paste, deletions, unverified typed prose and ordinary changes elsewhere cannot start capture. A deliberate rewrite of a single dictated word can look like a correction, so every promotion requires approval.

STT stores the short source and target, count and decision locally. A status bar button appears when a pair reaches the threshold. Learning lists observations even before the threshold. Select a pair to Remember, Ignore, Reject or choose Never suggest. Ignoring and rejecting keep the decision visible. Never suppresses further observations of that pair. Clear history also removes suppression. Up to 2,000 recent pairs are retained in addition to explicit exclusions. Switching learning off stops new inferred observations. Approved terms persist independently. Delete them separately.

## Discover terms in documents

Choose **Discover** and select UTF-8 text or Markdown files or one folder. Folder selection includes subfolders. The worker skips symlink entries and can be cancelled. It counts recurring names, adjacent proper names, capitalized identifiers, acronyms, hyphenated words and longer recurring words. It skips many common words, headings, links, paths and fenced or indented code. These heuristics will miss some names and include ordinary words.

Filter by count, document count, category, initial capital and dictionary membership. Choose the destination, edit spellings and variants if known, reject unwanted rows and select what to add. Only **Add selected** saves terms. New candidates use Suggest. No speculative pronunciations are generated. The database contains no source document or audio. The editor’s normal draft recovery is separate.

See [transfer and recovery](vocabulary_import_export.md) and [portable profiles](portable_profiles.md).
