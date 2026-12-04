# Tests for roblox-vfx pack inspector

Everything here is offline. The fixtures are our own: built by our lune script with made-up asset ids (1001 to 1005), never from a pack file.

## Run
```
sandbox-exec -p '(version 1)(allow default)(deny network*)' /usr/bin/python3 -I -B scripts/pack-inspect/tests/test_rbxm_vfx_manifest.py -v
sandbox-exec -p '(version 1)(allow default)(deny network*)' python3.14 -I -B scripts/pack-inspect/tests/test_rbxm_vfx_manifest.py -v
```
Run both: Python 3.9 proves the zstd warning and exit 3, Python 3.14 proves that zstd files read the same as LZ4 ones. One zstd test is skipped on each Python, by design. Outputs go to a temporary folder that is removed at the end; set `RBXM_TEST_OUT=<folder>` to keep them (one subfolder per Python). Nothing is written inside the skill folder.

## What the tests cover
- The Python reader on the LZ4 fixture: class counts, asset ids, saved script text, CFrames (full matrix and all 24 one-byte rotations, checked against lune), enum names, Beam/Trail targets with their own CFrames when two Attachments share a name, one attribute of every type, the MeshPart quirk kept as stored.
- zstd chunks on both Pythons.
- Broken input: truncated property (exit 4), unknown attribute type (exit 4), chunk size mismatch (exit 3), not an rbxm or XML (exit 5), a bad file among good ones, no arguments (exit 2).
- scripts/pack-inspect/recipe_tables.py: passes on the real lune dump, fails with exit 1 on a moved or turned Attachment, a changed enum, a changed CurveSize, swapped same-name targets and a missing partner file.
- The security grep in references/packs.md: it must hit all nine lines marked `-- flag` in the fixture script and none of the clean lines. Keep exactly one `grep -n -E` pattern in that file; the test reads it from there.

## Rebuild the fixtures (only when the fixture design changes)
Build into a scratch folder first, check, then copy into `scripts/pack-inspect/tests/fixtures/`.
```
sandbox-exec -p '(version 1)(allow default)(deny network*)' lune run scripts/pack-inspect/tests/make_fixture.luau <scratch>
sandbox-exec -p '(version 1)(allow default)(deny network*)' python3.14 -I -B scripts/pack-inspect/tests/make_zstd_fixture.py <scratch>/fixture.rbxm <scratch>/fixture_zstd.rbxm
sandbox-exec -p '(version 1)(allow default)(deny network*)' lune run scripts/pack-inspect/lune_vfx_dump.luau <scratch> <scratch>/fixture.rbxm
```
Then copy `fixture.rbxm`, `fixture_zstd.rbxm` and `fixture.rbxm.lune.json` into `scripts/pack-inspect/tests/fixtures/`. Every value set in scripts/pack-inspect/tests/make_fixture.luau is asserted in scripts/pack-inspect/tests/test_rbxm_vfx_manifest.py: change both together. lune 0.11.1 was used for the shipped fixtures.
