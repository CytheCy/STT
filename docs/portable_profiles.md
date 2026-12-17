# Move STT preferences between computers

1. Open Ctrl+Shift+V → Transfer → **Export User Profile**. Choose dictionaries and groups. Save the JSON file somewhere private.
2. Transfer the file yourself. Install STT and [transfer the speech model](model_installation.md) separately. Vocabulary and editing work before a model is installed.
3. On the destination choose **Backup Current Profile**, then **Import User Profile**. Review the proposed entries and preferences. Keep, merge, replace selected entries or import into a new dictionary. Choose whether to replace book options and the listed preferences. Check any changes to command activation or prefix before accepting.
4. Reassociate local folders and verify the active dictionaries. Test a few phrases. If necessary, **Restore Previous Profile** before another import or bulk change replaces the rollback slot.

The portable format extends [dictionary JSON v1](vocabulary_import_export.md) with allowlisted preferences. Dictionary IDs link entries across machines. Personal uses the fixed ID `personal`. Copying into a new book generates new IDs.

| Group | Contents |
| --- | --- |
| Editor | Font family, point size, margins, wrapping and confirmation for unsaved text |
| Shortcuts | F9/F10 enablement and Remember shortcut |
| Dictation and cleanup | Selected profile, built-in exclusions, Custom rule modes and review policy |
| Filler words | Custom filler expressions and per-expression modes |
| Spoken commands | Activation, prefix, editing, prefix requirement, literal escape and disabled commands |
| Typography | Custom quotes, apostrophes, ellipsis and dash choices |
| Vocabulary options | Profile enablement, approximate offers and learning threshold |

The three built-in profiles are defined by the installed application. Unselected Custom fields retain destination values. Export the cleanup group as well as individual preferences to bring their rule enablement. The new machine keeps its own microphone consent, hardware settings, model location, CPU tuning, calibration, local folders, geometry, recent files and recovery data. No audio, transcript history, drafts, pending learning, suppression list or learning consent is exported. User-written notes and vocabulary remain visible in the export.

The dictionary batch is atomic. Settings are stored separately in QSettings and synced after the database commits. A filesystem failure between those steps may require restoring the backup. This is a manual transfer with no account, cloud sync or cross-machine conflict resolution service.
