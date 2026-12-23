# Independent review: 5fde3017a4..HEAD (cc006d7)

VERDICT: land - after removing the stale duplicate blocks and shadowed tests the
rebase re-added from pre-rebase branches, the remaining diff is new test coverage
only (65 lines), the suite is green, and nothing already on master is removed or
reverted. Fix commit: 4214c79.

Review of 23 commits (master..HEAD; net diff 6 files, +387/-0). I assumed the
diff was wrong and checked every added file: SKILL.md, README.md,
tests/test_skill_md.py, land-report-12222201.txt, rv-land-12222201.txt and
reports/LANDING_LEDGER_1223.tsv.

## Findings

1. SKILL.md:43-59 (fixed) - 8d6e35a kept both sides of the swarm-routing-doc
   conflict: a second generated routing block between the same
   `<!-- routing:begin -->` / `<!-- routing:end -->` markers plus an orphan
   `## Gemini via agy` heading with no section body. The second block is stale
   (its lanes have author date 2026-12-16, 8f839cf), while master already has the
   current block from d8dc5d6 (2026-12-22, `git log -S routing:begin master`
   shows only that commit). Two contradictory tables under identical markers also
   break any consumer that parses the first/last marker pair. Removed; SKILL.md is
   now identical to master.

2. README.md:14-17 (fixed) - a second quickstart block (`cd delegate-skill` +
   `mkdir` + `ln -sfn "$(pwd)"` + tests) was concatenated after the one master
   already has. Master's quickstart was fixed separately in 7902c3d
   (`ln -sfn "$(pwd)/delegate-skill"`), so this is stale-base damage, not a new
   fix. Removed; README.md is now identical to master.

3. tests/test_skill_md.py:107 (fixed) - `URL_PATH_CHAR` was added but is unused;
   `_url_end` balancing is what handles bracketed URL paths on master.

4. tests/test_skill_md.py:567/591, 581/1014, 605/1032 (fixed) - cc006d7 re-added
   tests already on master under the same names
   (`test_outside_fence_lines_skip_fenced_blocks`,
   `test_tilde_and_indented_fences_are_scanned`,
   `test_indented_fences_are_scanned`). The copies are AST-identical to master's;
   Python keeps only the last definition, so the earlier ones silently never run.

5. tests/test_skill_md.py:1131,1135,1139 (fixed) - three identical copies of
   `test_no_other_host_paths`, a test 7a0131d deliberately removed from master
   (duplicate of find_host_path coverage in test_no_host_specific_paths). Merging
   would revert that cleanup three times over. Removed all three.

6. reports/LANDING_LEDGER_1223.tsv:239 (not changed, flagged) - `swarm-routing-doc`
   is classified `LAND` and records a conflict-resolved merge, but its content is
   superseded by d8dc5d6 on master; that row is what produced finding 1. The
   ledger is the record of the pass, so I left the row and report it instead.

## Main-side check

Main already has the same changes another way: the routing block (d8dc5d6), the
quickstart (7902c3d), and the duplicate tests (present on master). Merging this
branch as reviewed would have re-added a stale routing table and a test master
removed, but would not have deleted or reverted any file content (the range has
zero deletions). The rebase conflict commit cc006d7 did keep main's
frontmatter-empty-block fix and its CRLF sample; all master tests still pass.

## Ledger spot-check (limited by this worktree)

Only 3 refs exist here, so branch tips cannot be re-verified. Of the 240 data
rows, 89 shas are present in this clone; every row whose sha is present is
consistent with its class (all `in-main` ones are ancestors of bf9d77d, no
non-`in-main` sha is), there are no duplicate branch rows, and the added report
files contain no host-specific paths (the land report's earlier leak is redacted
at line 17).

## Commands run

- git log --oneline 5fde3017a4..HEAD; git diff --stat 5fde3017a4..HEAD
- git diff 5fde3017a4..HEAD -- README.md SKILL.md tests/test_skill_md.py land-report-12222201.txt rv-land-12222201.txt
- git show 8d6e35a -- SKILL.md; git show 68fca58:SKILL.md; git show d8dc5d6:tests/test_skill_md.py
- git log -S routing:begin --oneline master; git log -S hy4free --oneline --all
- git merge-base --is-ancestor 7a0131d master; git log -S 'ln -sfn "$(pwd)/delegate-skill"' --oneline master
- python3 AST duplicate-method check + ledger sha/ancestry/duplicate-row check
- python3 tests/test_skill_md.py -> Ran 80 tests, OK before the fix; Ran 79 tests, OK after
- python3 tests/test_skill_helpers.py -> Ran 6 tests, OK
- git diff master -- SKILL.md README.md tests/test_skill_md.py (after fix: only 65 added test lines remain)

VERDICT: land - the only defects were stale duplicates from pre-rebase branches (fixed in 4214c79); the rest of the range is reports and new test coverage, and no main work is removed or reverted.
