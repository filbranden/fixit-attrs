# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-05-04

### Added
- Initial release.
- `UpgradeAttrsAPI` Fixit lint rule that rewrites the legacy `attrs` API
  (`@attr.s` / `@attr.attrs` / `@attr.attributes` / `attr.ib` /
  `attr.attrib` / `attr.attr`) to the modern API (`@define` / `field`),
  resolving names through any import alias style.
- `@attr.dataclass` use sites are reported but intentionally not
  auto-rewritten — see the README for the rationale.
- The required `from attrs import …` statement is automatically added
  to any rewritten file, listing only the names actually used. If the
  file already has a bare `from attrs import …` line, missing names are
  appended to it; otherwise a new line is inserted after any leading
  module docstring and any `from __future__ import …` lines.

[Unreleased]: https://github.com/filbranden/fixit-attrs/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/filbranden/fixit-attrs/releases/tag/v0.1.0
