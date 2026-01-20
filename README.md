# schemadiff

Compare two table schemas from CSV, JSONL or SQL DDL and get added, removed, retyped and renamed columns — with a migration hint.

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.8.0-informational)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-202%20passing-brightgreen)](tests/)

`schemadiff` answers the question you ask during every data migration: *what
exactly changed between these two files?* It infers types from a CSV header and
its values, from JSON Lines documents, or by parsing `CREATE TABLE` statements,
then classifies every difference and prints the SQL that would move you from one
shape to the other.

