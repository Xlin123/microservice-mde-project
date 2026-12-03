# Model serialization decisions

| # | Decision | Why |
|---|---|---|
| 1 | Issue #5 is verified by a committed headless check (`tools/model-check/`) plus a manual Papyrus reopen, rather than by a document alone. | The check can be rerun after every Papyrus save, and its loading code is the pipeline's input step. |
| 2 | The check uses EMF and UML2 only, not Epsilon. | Those jars ship with Papyrus; Epsilon is an extra install that loading a model does not need. |
| 3 | The round trip saves to memory and reloads under the original URI. | The model file is never written, and relative profile paths resolve as they do on disk. |
| 4 | Tagged values are compared and reported as effective values, with defaults marked. | EMF does not mark default-valued tags as set, so comparing stored values would miss them. |
| 5 | A model applied at an older profile definition fails the check. | Tags added or changed in later definitions may be missing or misread until the profile is re-applied. |
