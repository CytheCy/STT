# Dictionary transfer and recovery

Use **Vocabulary → Transfer**. Choose one dictionary on the Dictionaries tab, or All dictionaries for a group. The text search filter does not limit exports. Imports accept local UTF-8 files up to 256 MiB. Keep these files private.

| Format | Fields and behavior |
| --- | --- |
| JSON v1 | Books with IDs, names, priorities and enabled state. Terms include membership, ID, spelling, variants, mode, case and boundary flags, spacing and punctuation options, context, profile, category, notes, dates, origin and statistics. The top-level keys are `version`, `books`, `terms` and `settings`. Dictionary exports have empty settings. |
| CSV | STT writes a header with STT1 Preferred, Forms JSON, Category and Notes. Forms JSON is an array in a quoted CSV cell. Cells beginning with =, +, -, @ or an apostrophe after whitespace receive a protective leading apostrophe. The STT reader removes that one prefix for this header. Plain CSV without the header takes preferred text followed by one variant per column. |
| TXT | One preferred spelling per nonblank line. No variants. |

CSV and TXT flatten membership, generate new IDs and use Suggest with default matching settings. Choose the destination first. With All dictionaries selected it defaults to Personal. Plain lists can supply capitalization and approximate candidates. Avoid opening untrusted external CSV files in spreadsheet software.

**Preview import** lists incoming forms, modes, membership, existing names, duplicates and possible conflicting alternatives within a dictionary. Invalid rows block the entire import. Keep skips existing terms. Merge combines variants for the same preferred spelling. Replace updates selected existing rows and adds new rows. New dictionary flattens the group into one initially disabled dictionary. Duplicate spellings with separate IDs can be intentional in JSON, for example two contexts for one name. Existing book settings stay local unless selected for replacement. Resolve conflicting book names by choosing a new dictionary or renaming first. Run Check conflicts after import to inspect interactions across books.

Validation and planning precede a single SQLite write transaction. Foreign-key, validation and uniqueness failures roll back the batch. No imported pattern or script runs. Review automatic rules carefully, particularly when importing folder-restricted projects on another computer. Folder restrictions do not travel.

## Local storage

The private directory is `$XDG_DATA_HOME/STT` or `~/.local/share/STT`. The database `vocabulary.sqlite3` is plaintext. It contains approved terms, statistics, local folder associations and any optional short learning pairs. Back up separately from documents, models and recordings. The database API also provides `Repository.backup(path)` using SQLite online backup and an integrity check. Keep full database backups local because they include learning history and folder paths.

**Backup Current Profile** writes `previous.json` in the same directory. A bulk change, deletion of a dictionary or import updates this single rollback slot before writing. To retain an older version, export a separate profile. **Restore Previous Profile** replaces all books, entries and supported settings after confirmation. It does not restore deleted local folder bindings or unapproved learning history. Recheck project restrictions after restoration.

If storage fails, stop editing vocabulary. Close all STT windows, preserve the database and any journal files together, and check space and permissions. For corruption, move the damaged set aside before starting STT to create a fresh database. Use Restore Previous Profile or import a known-good export. Alternatively restore an intact full SQLite backup while STT is closed. An unsupported schema is refused. Do not downgrade or overwrite the only copy. The editor can still operate without a vocabulary index.
