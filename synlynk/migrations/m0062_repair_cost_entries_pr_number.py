"""Repair ledgers that advanced past migration 16 without the PR column."""

from synlynk.migrations import Migration
from synlynk.migrations.m0016_cost_entries_pr_number import MIGRATION as M0016


MIGRATION = Migration(version=62, name="repair_cost_entries_pr_number", up=M0016.up)
