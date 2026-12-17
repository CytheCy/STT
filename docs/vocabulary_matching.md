# Vocabulary matching

The recognizer supplies final text. Stage 3 parses commands once and normalizes the insertion. Vocabulary runs on that surface text. Whole-phrase Markdown or technical protection, literal escape, editing operations, disabled profiles and an empty index bypass matching. Formatting can still precede a correction, for example “pie side six period” can become “PySide6.” An entry producing “Computer delete last paragraph” inserts those words as text.

## Literal rules

Preferred spelling is emitted exactly. An empty list of variants matches the preferred spelling itself for capitalization. Otherwise list all wanted forms, including the preferred one if desired. Fields are literal Unicode text with no pattern language. Entries allow up to 32 forms, each up to 160 characters. Notes allow 1,024 printable characters.

The index partitions forms by spacing and punctuation flags. Within each group the leading normalized character selects candidate lengths for direct string lookups. Case folding and composition of Latin combining marks retain a map to the source, including length-changing folds. Case-sensitive candidates also compare the original surface after selected separator normalization. Matching uses Python offsets. The editor translates to UTF-16 positions. This is English-oriented processing, with no general grapheme segmentation or morphological analysis.

Whole-word mode protects letters, digits, combining marks, underscores, hyphen compounds and internal apostrophes. A trailing possessive ’s or 's can follow a match. Plurals need their own forms. Turn whole-word mode off only for deliberate substring changes. Horizontal runs of spaces can be normalized. Optional punctuation tolerance treats commas, semicolons, hyphens and en or em dashes as spaces. A full stop stays a boundary. Earlier cleanup may already have changed punctuation, case or spacing.

## Eligibility and precedence

A dictionary must be enabled. A local folder restriction also has to match. A project is an enabled dictionary, optionally restricted to a saved document tree. Select one profile, an immediately preceding or following sequence, any nearby word or excluded words. Context tests use case-folded words and ignore punctuation. The window spans 1–32 words on each side with a default of five. Missing required words fail the test. An exclusion with no surrounding words fails closed. Only supplied text is visible. Future speech cannot be predicted.

Among overlapping eligible candidates, compare the following in descending importance.

1. Literal rules ahead of approximate offers.
2. Dictionary priority, from −1,000 to 1,000. Raise a project above Personal to override it.
3. A qualified rule ahead of a general one.
4. Longer matched source span.
5. Exact original surface and then case sensitivity.

Equal ranks with different targets or overlapping ranges produce a conflict for review. Equivalent rules favor Suggest. Other lower-ranked overlaps are suppressed. Replacements are applied from the right in one pass. A rule mapping A to B cannot trigger a second rule mapping B to C. The catalog audit flags shared forms, possible shadowing, common words, chains and cycles. It is a warning tool and can flag mutually exclusive contexts. Common-word coverage is finite. All new entries start on Suggest. For example, require “Captain” before “cream” and exclude “coffee” to use “Crem” selectively. No semantic inference occurs.

## Approximate review

The optional index groups alphabetic preferred forms by the first three folded letters and length. A capitalized token of 6–32 letters can generate candidates in three neighboring length buckets. Buckets over 64 entries are skipped. A short exclusion list reduces common-word noise. A single insertion, deletion or substitution may offer a spelling. This inexpensive edit test avoids a phonetic dependency. It misses many sound-alike terms and can offer unrelated names. It never auto-applies. Explicit variants are more predictable.

## Across results

STT inserts each result immediately. For a subsequent result it may consider the previous 256 characters of an adjacent verified insertion. Session and consecutive IDs, catalog generation, anchor, document revision, text and retained history must agree. Commands, earlier vocabulary changes or suggestions, trailing joining space, protected text or missing history break this path. No match wholly inside the previous segment is applied. A crossing match includes only the relevant tail in the new edit block. Undo restores the earlier insertion. A manual change invalidates unsafe review operations. This conservative policy can miss long phrases, phrases split over three segments or a longer continuation after a shorter correction already fired.
