"""Vendored stand-in for the Discovery Engine's `phase0` package.

The MVP reuses the parent project's Groq client (architecture §4: no second
key, no second client). That works on the machine where both trees sit side
by side and nowhere else — a deployed copy has no parent directory at all.

`build/config.py:add_parent_to_path()` puts the REAL parent first when it
exists, and this vendored copy second, so local runs are unchanged and a
deployment still has a working client. The package path is mirrored exactly
(`phase0.llm.groq_client`) so no call site had to change.
"""
