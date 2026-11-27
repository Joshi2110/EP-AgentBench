"""Shared skip markers. EP-Agent's code-execution tool uses macOS sandbox-exec and refuses to
run elsewhere (by design: it never falls back to unsandboxed execution), so episode tests that
execute agent code can only run on macOS."""

from pathlib import Path
import sys
import unittest

MACOS_SANDBOX = sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file()
requires_macos_sandbox = unittest.skipUnless(
    MACOS_SANDBOX, "EP-Agent execution requires macOS sandbox-exec; it refuses to run unsandboxed")
