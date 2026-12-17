# Fork Rebase, Merge & Code Review Checklist

This fork tracks `ACE-Music/ACE-Music-V1-Flash` by rebasing `custom/vocal-language` onto `upstream/main`.

## Automated CI Gate (`fork-cli-release.yml` -> `review` job)
Every push to `custom/**` and every release build runs the `review` job alongside `checks` and `windows-cli`:
- Fails if `<<<<<<<`, `=======`, or `>>>>>>>` conflict markers exist anywhere in `src/`, `acemusic/`, `skills/`, `docs/`, or `.github/`.
- Fails if any tracked file starts with a UTF-8 BOM (`0xEF 0xBB 0xBF`).
- Runs `node --test src/tests/web/html.test.cjs` (balanced structural HTML tags, no stray container text, unique IDs, unique non-radio form field names) and `node --test src/tests/web/locales.test.cjs`.
- Runs `python -m compileall -q acemusic src/tests`.

## Required Pre-Push / Post-Rebase Review Steps
1. **Create a backup branch first**: `git branch -f backup/pre-vX.Y.Z-rebase HEAD`.
2. **Adopt upstream replacements**: if upstream adds an equivalent backend/UI feature, drop redundant fork code rather than maintaining two paths.
3. **Check every conflict hunk completely**: after resolving conflicts and before `git rebase --continue`, verify `git grep -n -E "^(<{7} |={7}$|>{7} )"` returns nothing and `git diff --check` is clean.
4. **Audit the net fork diff** (`git diff upstream/main..HEAD`) on `src/web/index.html`, `src/web/app.js`, `acemusic/`, and `src/crates/acemusic/` to catch silent auto-merge misplacements (such as closing tags landing outside their container or Music controls leaking into Speech/SFX `audio.cpp` tasks).
5. **Run all local verification before pushing**:
   - `node --test src/tests/web/*.test.cjs`
   - `uv lock --check`
   - `uv run python -m unittest src/tests/test_lm_prompt.py src/tests/test_cover.py src/tests/test_encoding.py src/tests/test_engine_boundary.py src/tests/test_runtime_install.py src/tests/test_native_archive.py src/tests/test_solver.py src/tests/test_session.py src/tests/test_whole_song.py src/tests/test_lora.py src/tests/test_generation_progress.py src/tests/test_reference_audio.py src/tests/test_audiocpp.py`
