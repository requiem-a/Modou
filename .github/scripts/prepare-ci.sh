#!/bin/sh
# CI checkout preparation.
# - track3 tests write into a gitignored .test-runs/ directory that must exist.
# - track5 symlink fixtures cannot be carried by snapshot pushes; recreate
#   them with exactly the targets recorded in the source repository.
set -eu

mkdir -p projects/track3-adapters/.test-runs

cd projects/track5-integration/tests/fixtures
ln -sf entry_component.py entry_component_link.py
ln -sf entry_component_link.py entry_component_chain.py
ln -sf entry_component_directory_target.py entry_component_directory_link.py
ln -sf ../../PROGRESS.md entry_component_nonpython_link.py
ln -sf entry_component_missing_target.py entry_component_broken_link.py
ln -sf entry_component_broken_link.py entry_component_broken_chain.py
ln -sf entry_component_loop_b.py entry_component_loop_a.py
ln -sf entry_component_loop_a.py entry_component_loop_b.py
