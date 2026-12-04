import re

from evals.golden_dataset import GOLDEN_CASES
from regwatch.analysis.prompts import FEW_SHOT_EXAMPLES


def _article(ref):
    return re.sub(r"(\(\w+\))+$", "", ref.strip())


def test_few_shot_examples_do_not_teach_the_articles_the_eval_expects():
    cited = {_article(r) for r in re.findall(r'"regulation_ref": "([^"]+)"', FEW_SHOT_EXAMPLES)}
    expected = {_article(g["regulation_ref"]) for c in GOLDEN_CASES for g in c["expected_gaps"]}
    assert cited and not cited & expected
