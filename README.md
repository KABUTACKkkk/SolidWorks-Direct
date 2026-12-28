# SolidWorks Direct

[简体中文](README.zh-CN.md) · **v0.9.0**

I'm a SOLIDWORKS enthusiast and spend a lot of time using it for everyday engineering work. I built this Skill to let AI agents work directly with SOLIDWORKS and automate the modeling tasks I repeat most often.

SolidWorks Direct uses Python and the SOLIDWORKS COM API to create and inspect native, editable CAD files. It runs locally with an existing SOLIDWORKS installation, without a separate SOLIDWORKS add-in.

## Features

Features verified on SOLIDWORKS 2024 SP5:

- Native parametric part modeling and assembly generation.
- Sketch constraints, driven dimensions, global variables and equations.
- Feature rebuild checks and sketch status auditing.
- Assembly mates, position checks, interference inspection and material and mass properties.
- Editing independent model copies and preserving the original files.
- CAD geometry export and geometric consistency checks.
- Automatic fluid-domain extraction and export of fluid-domain geometry for CFD simulation.

## What's new in v0.9.0

- Three native modeling workflows: **schematic**, **engineering** (default), and **manufacturing**. Choose the level of part separation and assembly detail for the job.
- Multi-body parts with individually named bodies, colors and transparency.
- Native extrusion, cuts, revolved features, sweeps and lofts, with sketch audits and rebuild checks.
- Real assembly mates, nested subassemblies, and batch component insertion for large assemblies.
- Checkpoint-based continuation of saved projects and synchronized changes to shared parameters in a separate project version.
- Native drawing and BOM output for tested sample parts; orthographic views and isometric previews.
- Project packaging, reference relocation and reopening verification.

### Benchmarks

SOLIDWORKS 2024 SP5, local native COM tests on independent sample projects. All five scale tests passed sketch audits, mate checks, static interference checks, save/reopen and reference verification.

| Distinct part files | Component instances | Mates | Peak project windows | Total time |
|---:|---:|---:|---:|---:|
| 10 | 10 | 18 | 2 | 77.8 s |
| 30 | 30 | 58 | 1 | 40.9 s |
| 50 | 50 | 98 | 1 | 65.2 s |
| 100 | 100 | 198 | 1 | 138.5 s |
| 10 | 201 | 400 | 1 | 177.5 s |

58/58 offline tests passed; 12/12 sample and legacy task syntax checks passed. The 30+ file cases used the native parameter-family and bulk insertion workflow; these timings are individual measured samples. See [verification report](reports/verification.md).

## Lower AI usage

Reusable local Python workflows reduce the need to generate repetitive CAD code and repeatedly inspect long tool outputs.

In two development runs on December 24, 2026, the measured increase in the Codex 5-hour usage meter went from 7 to 4 percentage points (about **43% lower**), while output tokens fell from 11,039 to 4,935 (about **55% lower**).

| Development run | 5-hour usage increase | Output tokens |
|---|---:|---:|
| Earlier run (stage 4) | +7 pp | 11,039 |
| Later run (stage 5) | +4 pp | 4,935 |

These are observed development-run results; the tasks differed, so they are not a controlled same-task benchmark.

## Getting started

Requirements: Windows, SOLIDWORKS 2024 and Python 3.12.

Clone the repository and place the Skill folder in your agent's local Skills directory. For Codex, the folder is `~/.codex/skills/solidworks-direct`. Create the local virtual environment and install the dependencies from the repository:

```powershell
py -3.12 -m venv "$HOME\.codex\venvs\solidworks-direct"
& "$HOME\.codex\venvs\solidworks-direct\Scripts\python.exe" -m pip install -r requirements.txt
```

Open SOLIDWORKS first, then ask your agent to use `$solidworks-direct`. See [SKILL.md](SKILL.md) for the local workflow and [verification notes](references/status.md) for the tested features.

The default output root is `D:\SW模型`; create this directory on a D: drive or specify an output directory supported by the task. Use a unique project name. For PDF analysis, install the optional PyMuPDF 1.25.5 dependency separately under its applicable license; see [drawing guide](references/drawing.md). For upgrades, retain a copy of your prior Skill folder outside the active Skills directories first.

## About

This is a personal project built around my daily workflow. Thanks for visiting!

SOLIDWORKS is a trademark of its respective owner; this is an independent project.