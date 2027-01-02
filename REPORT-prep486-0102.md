# ASKS 486 recount prep — read-only audit, 2027-01-02 04:50Z (branch lane/prep486-0102-swarm)
No repo, ledger or PR changed; nothing merged, pushed or dropped. Earlier remote report was stale (could not read host); this run read host swarm/bus/gh/routing/FLEET_TASKS. No tests run (audit only); existing branch fix d7ae046 untouched.
## 1. `swarm unlanded --fresh`, wait 90 s, `swarm unlanded` (fresh scan, 47 rows)
Waterfront 16 (12 land, 4 fix); agent-skills 1 (land); chimericlabs-llc 7 (3 land, 1 fix, 2 stale, 1 drop); claude-personas 1 (none); claude-remote-session-skill 1 (land); claudefolio-2 2 (land); cls-rsi 1 (land).
dispatchbench 1 (stale); kimi-delegate-skill 3 (2 fix, 1 land); mesh-proof 2 (land); research-artifacts 5 (3 fix, 2 land); swarm 6 (3 none, 1 drop, 2 land); walletradar 1 (land).
## 2. Owner claims (git/gh, bus 55399/55430)
55399 games-owner-1230: local main 557ad6f22ed1634b90dafe70b29668eb9a97f343 YES (ancestor of current main b7b09d1); job wf-carry-fixes-0102b YES exists but state=dropped, review land, drop "void: fix landed as c663b65..." and c663b65 is in main; "other 27 carried" NO (job dropped, not pending); "112 -> 27 rows" NOT VERIFIED (now 16 Waterfront rows; no snapshot of 112/27).
55430 swarm-map-lead-1226: kit PR 25 merge e4cd6bad983a49fd7fc4a8d3869a60a4cd19c21b YES; map PR 124 merge 4578a7d17552ef6b706fb5f1bfd3e505caa90e32 YES; "5 rv rows closed with swarm drop" YES (rv-sec-agent-swarm-map-t010117, rv-sm-quiet-0101, rv-hunt-agent-swarm-map-kit-t010120, rv-sec-agent-swarm-map-kit-t010116, rv-sec-agent-swarm-map-kit-t010119).
## 3. PR list from bus 55327 (state | head sha | CI | review verdict @ sha it names)
crss #597 MERGED | caff7460e7caeb19530c10ccaef4f55e8389d704 | shell-tests SUCCESS | land @2b6a4bb (report notes cited e7ab6b9 nonexistent)
crss #605 MERGED | b5e2b1756fbca428c634fd5fca0fa281b12b7c29 | shell-tests SUCCESS | land @3874312
crss #606 OPEN | 725833bc4919cfb1b0c1bb8d7e7a859bbe99d744 | shell-tests SUCCESS | land rv-n/a, no sha named (PR body; codex reviewed 725833bc49)
crss #609 CLOSED (superseded) | 997b9a5b4f4f6ab16d153d1dbfdf190c3537b5ab | shell-tests FAILURE | land @997b9a5
crss #611 OPEN | 432ace069047665139f9fa2d1f5b85203a8b3f1a | shell-tests FAILURE | land @b8fa8d26 (stale vs head; codex unresolved findings on 432ace06)
crss #613 MERGED | 4d21a99abaedc0ed9e0b9627f7760ae4872c51da | shell-tests SUCCESS | land @399cdd9cab
agent-skills #123 OPEN | ed813159fae1bad93e369d35f8fed1920c64cb70 | no CI | land @7ec49c19 (stale vs head)
agent-skills #124 OPEN | 1c95fa5cacfea25cb60c4d4df8fe013c92320e96 | no CI | land, no sha named (note-only review)
agent-skills #125 OPEN | 6f3d3087b9bedafd083554ca25df255ab9768567 | no CI | land @6f3d3087
agent-skills #128 OPEN | ba986644c8775509368492f68d803fb9e5ae7d32 | no CI | land @ba986644
agent-skills #129 MERGED | 65c1554126b6ada2dfc75a894c28589c83cf91d8 | no CI | land @65c1554
chimericlabs-llc #1058 OPEN | feb6f34dd9888657d701039d0d407e60cceb6ae0 | no CI | land @502eace9 (not head)
chimericlabs-llc #1069 OPEN | d2e0ec7eadb3ac23d583af584e999a54d9c1f47e | no CI | land @536a3cd6 (not head)
sealdrop #72 OPEN | 115daa11b703fb69dbeeec311e908d48bcda4ab6 | no CI | land @df44a34 (not head; PR body says reviewed 115daa11)
## 4. routing.json .landing.hold: no current unlanded row is covered by an active hold.
walletradar hold expired 2027-01-01T21:00Z (rv-hunt-walletradar-t010202 no longer covered); three-shores hold active to 2027-01-05T00:00Z but 0 rows; two swarm lane holds expired 2026-12-27, 0 rows.
## 5. FLEET_TASKS open rows owned by live sessions: FR018 (swarm-coorch), FA1 (sterling-v4-1229), AWS469a/AWS469b/AWS469c (aws-exit-1214). None names a branch; owners on main or non-git dirs, so none has a branch not in main.
## Ready to merge (PR, head sha, verdict)
crss #606 725833bc4919cfb1b0c1bb8d7e7a859bbe99d744 land (rv-n/a; CI pass, MERGEABLE)
agent-skills #128 ba986644c8775509368492f68d803fb9e5ae7d32 land @ba986644 (no CI, MERGEABLE)
sealdrop #72 115daa11b703fb69dbeeec311e908d48bcda4ab6 land @df44a34 (no CI, MERGEABLE; verdict sha precedes train merge)
## Rows to drop with proposed --why
supply-chimericlabs-llc-games-es-sun-mov-js-20270101: --why "no landed proof"; supply-claude-personas-hooks-eval-replay-py-20270101-cont: --why "no landed proof"
fx-boxreturn-0101-again-cont: --why "no landed proof"; pair-refactor2-1231-r2: --why "no landed proof"
pair-tests-fold-1231-cont-cont-cont-cont: --why "no landed proof"; rv-fw-meter-commit-1221b-rq: --why "reviewer's own code not on main, verdict drop"
## Need a judgment
chimericlabs #1058 (verdict sha 502eace9 != head, MERGEABLE UNKNOWN); crss #611, agent-skills #123/#124/#125, chimericlabs #1069 open CONFLICTING with stale/no-sha verdicts.
stale unlanded rows (need re-review or drop): supply-dispatchbench-analysis-og-py-20270101-r1, supply-chimericlabs-llc-games-es-night-ferry-tin-76706b-20270101, supply-chimericlabs-llc-games-es-night-ferry-und-71baa6-20270101; 4 Waterfront fix rows and other fix rows need fix work.
