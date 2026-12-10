# Publish Gate Prototype (Dry Run)

This is an isolated proof of concept under G:\Games-dev\_parallel_research. It demonstrates a safe game-asset publishing boundary using the locally cloned Pyblish base library.

## What it does

1. Collects file entries from a versioned JSON manifest.
2. Validates relative paths, path containment, required files, role-specific extensions, non-empty files, selected file signatures and SHA-256 hashes.
3. Copies validated files to a unique job-scoped staging folder.
4. Verifies copied hashes while preserving nested relative directories.
5. Writes a promotion-plan.json that explicitly says dry_run=true, promotion_authorized=false, and published=false.

**It never writes to the central asset database, never publishes to a canonical asset folder, never overwrites an existing staged file, and never installs a package.**

## Layout

- pipeline.py — Pyblish Collector / Validator / Extractor / Integrator plugins.
- cli.py — command-line entry point.
- tests/test_pipeline.py — standard-library unittest coverage.
- ../vendor/pyblish-base — external source checkout; no pip install.

## Run

From PowerShell:

    Set-Location 'G:\Games-dev\_parallel_research'
    python -m publish_gate_prototype.cli --manifest '.\publish_gate_prototype\examples\demo_manifest.json' --input-root '.\publish_gate_prototype\examples\demo_input' --staging-root '.\publish_gate_prototype\scratch_staging'

The staging folder is created beneath scratch_staging\<asset_id>\v0001\<run_id>. Review promotion-plan.json.

## Manifest format

    {
      "schema_version": 1,
      "asset_id": "tree-oak-demo",
      "display_name": "Demo Oak Tree",
      "version": 1,
      "files": [
        { "path": "tree.glb", "role": "model", "required": true },
        { "path": "preview.png", "role": "preview", "required": false },
        { "path": "textures/albedo.png", "role": "texture", "required": false }
      ]
    }

Paths are relative to --input-root. Use forward slashes in manifest paths on every OS. Supported roles and formats are declared in pipeline.py.

## Tests

No pytest or other package installation is required for the test module itself:

    Set-Location 'G:\Games-dev\_parallel_research'
    $env:PYTHONPATH = (Get-Location).Path + ';' + (Join-Path (Get-Location) 'vendor\pyblish-base')
    python -m unittest discover -s '.\publish_gate_prototype\tests' -v

The only third-party runtime library used by the prototype is Pyblish Base from the adjacent vendor checkout. Pyblish Base is LGPL-3.0; see vendor\pyblish-base\LICENSE.txt. This prototype is not yet integrated into the main platform and is not a production publish implementation.

## Safety boundary

This is a research prototype only. Its only write destination is the caller-supplied staging root, which must be outside the input root. A successful result is a proposed staging package awaiting manual review; it is not a production publish. There is deliberately no promote command.
