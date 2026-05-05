"""
Generates one unittest method per VALID/INVALID case in
:class:`UpgradeAttrsAPI`, using Fixit's standard testing helpers.

Run with:  python -m unittest discover -s tests
       or: pytest tests/
"""

from fixit.testing import add_lint_rule_tests_to_module

from fixit_attrs.rules.upgrade_attrs_api import UpgradeAttrsAPI


add_lint_rule_tests_to_module(globals(), [UpgradeAttrsAPI()])
