# Release engineering guide

```mermaid
flowchart LR
  A[Platform wheels] --> B[Inspect ZIP directory and metadata]
  B --> C[Map installed names]
  C --> D[Union across builds]
  E[Reviewed versioned policy] --> D
  D --> F[Missing entries per artifact]
  E --> G[Missing platform tags]
  F --> H[JSON decision]
  G --> H
```

## Public API and CLI

Use pathlib.Path objects. `wheelgauge.Invalid` is a ValueError subclass for malformed or unsupported inputs. File errors raise OSError. The command line writes sorted-key JSON to stdout, diagnostics to stderr, and exits 0 for success, 1 for findings, 2 for invalid input.

- `inspect_wheel(path)` returns a frozen Surface with name, version, filename and frozensets tags and items. Name uses lowercase and collapsed punctuation. Identity comes from the single .dist-info directory and metadata. Filenames label results. The tool does not validate the wheel filename or check that its tags match headers.
- `snapshot(path)` returns a JSON-compatible policy from one reviewed build. Its inventory is a required minimum. It deliberately leaves tags and ignore empty. Review additions to the policy as you review API changes.
- `check(paths, policy=None, limit=50)` takes a sequence of files. The CLI also accepts directories and expands immediate *.whl children. File basenames must be unique. Artifacts must agree on normalized project and exact version. A single candidate needs a policy with required items or tags.

### Policy fields

```json
{
  "format": "wheelgauge/1",
  "project": "demo",
  "require": ["package:demo", "resource:demo/py.typed", "console_scripts:pack=demo.cli:main"],
  "ignore": ["resource:demo/windows-settings.json"],
  "tags": ["cp312-cp312-win_amd64"]
}
```

Require and ignore contain exact case-sensitive keys, without glob expansion. A key cannot be both. Ignore applies to every build. Use it sparingly. Tags are the exact expanded WHEEL Tag header strings required across the set. Extra tags are allowed. Use one policy per project, even when checking a newer version. Fields other than format and project may be omitted. Unknown fields and duplicate rules are errors.

### Mapping and output

Root paths and matching .data/purelib and .data/platlib paths share an installed namespace. Other .data paths use scripts, headers or data prefixes. .dist-info contents are excluded except selected metadata. Python .py and recognizable .so or .pyd extension filenames map to module, while __init__ maps to package. Type stubs use stub or stubpackage. Dot-separated import components must be identifiers. Other files map to resource with relative slash paths. Commands use console_scripts or gui_scripts and include name and whitespace-normalized target. A changed target can produce two absences. A package and module at the same import name are treated as ambiguous. Names do not prove a loader will import them.

`wheelgauge-report/1` includes ok, project, version, expected inventory size, artifacts with missing counts, missing_count across artifact/item pairs, missing_tag_count, missing_tags, samples and unused_ignores. Each sample gives the file, missing key, whether policy required it and one witness filename or null. Limit 0–1000 bounds diagnostic lists without reducing counts. Paths remain in the artifact summaries even at limit zero. Consumers should tolerate new fields. Version 0.x format changes require release notes.

The comparison uses the observed union minus ignored keys, plus explicit requirements. Even an addition on only one platform is flagged as missing elsewhere. Additions present everywhere are allowed. Counting uses set membership. Examples are sorted deterministically. Worst-case reporting work grows with artifacts times the union size, plus sorting. Inventory memory scales with observed names.

### Same GUI command, different target

Both builds advertise `DemoView`, so comparing names alone misses a change in
what the launcher calls. From the repository root, compare two synthetic wheels
without installing or running them:

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.fixtures import gui_matrix
from wheelgauge import check

with TemporaryDirectory() as folder:
    report = check(gui_matrix(Path(folder)))
    for sample in report["samples"]:
        print(sample["file"], "lacks", sample["missing"], "found in", sample["present_in"])
```

The Linux wheel lacks `gui_scripts:DemoView=demo.gui:launch` (present on Windows).
The Windows wheel lacks `gui_scripts:DemoView=demo.gui:main` (present on Linux).
These are two directions of one difference, not two missing launchers.
The metadata alone cannot tell you which callable is intended.

### Troubleshooting

- Many intentional differences usually mean the builds need separate comparisons or reviewed exact exceptions. Snapshot only from an independently inspected reference.
- Incomplete CI downloads can look like passing single-platform comparisons. List the exact required tags. Exclude old versions and duplicate basenames from the directory.
- Only wheel 1.0 and readable UTF-8 metadata using store or deflate are supported. Constraints include 128 artifacts, 25,000 members each, 1 MiB per inspected metadata file, 1,024 characters per path, 250,000 combined surface entries, 50,000 entries per policy list, and 32 MiB JSON. The ZIP reader parses the directory before the entry cap. Run within an isolated, memory-limited CI job.
