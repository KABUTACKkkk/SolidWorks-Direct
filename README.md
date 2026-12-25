# SolidWorks Direct

[简体中文](README.zh-CN.md) · **v0.8.0**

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

The default output location is the user's Documents folder under SolidWorks-Direct.

## About

This is a personal project built around my daily workflow. Thanks for visiting!

SOLIDWORKS is a trademark of its respective owner; this is an independent project.