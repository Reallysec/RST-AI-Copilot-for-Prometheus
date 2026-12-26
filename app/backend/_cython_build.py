# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Cython compile step — runs ONLY inside the Docker image build.

Compiles the license-enforcement modules — plus ``main.py``, which holds the
incident report gate — into native ``.so`` extensions, then deletes the
plaintext ``.py`` source. The shipped image therefore cannot have its Enterprise
gates patched out by editing a line, only by native-binary reverse engineering.

The source tree under ``app/`` stays plaintext Python: local development,
the eval suite and the Playwright E2E suite all run against the readable
source. Only the Docker image is obfuscated.

Invoked by the Dockerfile's ``compiler`` stage:

    python backend/_cython_build.py

Requires Cython, setuptools and a C toolchain — all build-time only (see
app/requirements-build.txt).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from setuptools import Extension, setup
from Cython.Build import cythonize

HERE = Path(__file__).resolve().parent

# Modules compiled to native .so.
TARGETS = [
    "main.py",
    "license_state.py",
    "heartbeat.py",
    # Signature check and trust anchors for updates and content packs: compiled, it
    # accepts no other key (KEY_OVERRIDE_ALLOWED).
    "signed_token.py",
    "platform_ops_routes.py",
    # Trust anchors for content packs and release manifests: as plain .py the
    # embedded-key pin in _public_pems() is a one-line edit away.
    "content_store.py",
    "release_store.py",
    # The engines, the Enterprise gate, and modules holding the other edition checks.
    "feature_unlock.py",
    "auth.py",
    "llm_router.py",
    "premium/alert_investigation_core.py",
    "premium/alert_triage_core.py",
    "premium/detection_rule_core.py",
    "premium/platform_ops_core.py",
    # Every Enterprise module, licensing included; none in a tree without ee/ (open source build).
    *sorted(p.relative_to(HERE).as_posix() for p in HERE.glob("ee/*.py")
            if p.name != "__init__.py"),
]


def _ext_name(t: str) -> str:
    """"premium/x.py" -> "premium.x", so --inplace drops the .so in premium/."""
    return Path(t).with_suffix("").as_posix().replace("/", ".")

# binding=True is REQUIRED: FastAPI introspects route-handler signatures
# (inspect.signature + annotations) to build request models. Cython's
# non-binding functions are not introspectable, so FastAPI would fail to
# wire up the routes. language_level=3 refuses Python-2 idioms.
# annotation_typing=False: by default Cython enforces builtin annotations and accepts
# the exact type only. output_lang.t() returns a str subclass, so a compiled function
# annotated ``str`` raised TypeError on it, in the image but never in the tests
# (plain Python): /api/license/status failed on a license with a load error.
COMPILER_DIRECTIVES = {
    "language_level": "3",
    "binding": True,
    "always_allow_keywords": True,
    "embedsignature": False,
    "annotation_typing": False,
}


def main() -> None:
    # build_ext --inplace drops each <module>.<abi>.so next to its source,
    # which means "in the current working directory" for loose (non-package)
    # files — so run from the backend/ directory.
    os.chdir(HERE)
    os.environ.setdefault("SETUPTOOLS_USE_DISTUTILS", "stdlib")

    missing = [t for t in TARGETS if not (HERE / t).is_file()]
    if missing:
        print(f"FAIL: target source(s) not found: {missing}", file=sys.stderr)
        raise SystemExit(2)

    sys.argv = [sys.argv[0], "build_ext", "--inplace"]
    # Bare-stem Extension names ("main", not "backend.main"). backend/ has an
    # __init__.py, so passing plain paths would make Cython auto-name each
    # extension "backend.<stem>" — and `build_ext --inplace` would then drop
    # the .so into a nested backend/backend/ directory. A bare name keeps
    # --inplace placing each .so directly next to its source. The runtime
    # dotted name (backend.<stem>) is assigned by the import system, so the
    # relative imports inside the compiled modules still resolve correctly.
    extensions = [Extension(_ext_name(t), [str(HERE / t)]) for t in TARGETS]
    setup(
        name="rst_copilot_obfuscated",
        ext_modules=cythonize(
            extensions,
            compiler_directives=COMPILER_DIRECTIVES,
            quiet=False,
            nthreads=0,
        ),
        script_args=sys.argv[1:],
    )

    # Confirm every target produced a .so BEFORE deleting any source — a
    # failed compile must leave the tree intact so the build fails loudly.
    produced: list[str] = []
    for t in TARGETS:
        stem = Path(t).stem
        sos = sorted((HERE / t).parent.glob(f"{stem}*.so"))
        if not sos:
            print(f"FAIL: Cython produced no .so for {t}", file=sys.stderr)
            raise SystemExit(2)
        produced.extend(p.name for p in sos)

    # Strip the plaintext source and the Cython .c intermediate of every
    # compiled module — defence-in-depth: ship exactly one artefact.
    for t in TARGETS:
        (HERE / t).unlink(missing_ok=True)
        (HERE / t).with_suffix(".c").unlink(missing_ok=True)

    build_dir = HERE / "build"
    if build_dir.is_dir():
        shutil.rmtree(build_dir)
    for egg_info in HERE.glob("*.egg-info"):
        shutil.rmtree(egg_info, ignore_errors=True)

    print(f"[cython-build] compiled + stripped {len(TARGETS)} module(s):")
    for name in produced:
        print(f"  - {name}")

    # The build script itself is build-time only — don't ship it in the image.
    (HERE / "_cython_build.py").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
