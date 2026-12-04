import logging

from langfuse.api import NotFoundError

from regwatch.platform.config import get_langfuse
from regwatch.analysis.prompts import ANALYZER_PROMPT

logger = logging.getLogger(__name__)

PROMPT_NAME = "compliance-analyzer"


def _production_exists(langfuse) -> bool:
    try:
        langfuse.get_prompt(PROMPT_NAME, label="production", cache_ttl_seconds=0)
        return True
    except NotFoundError:
        return False


def ensure_prompts() -> None:
    """Register a new version as staging. Only a brand-new environment (no
    production version yet) also gets the production label, so the app can run;
    after that production moves only through promote_prompt, after the eval gate."""
    langfuse = get_langfuse()
    labels = ["staging"] if _production_exists(langfuse) else ["staging", "production"]
    langfuse.create_prompt(
        name=PROMPT_NAME,
        prompt=ANALYZER_PROMPT,
        labels=labels,
    )
    logger.info("Prompt %s registrado con labels %s", PROMPT_NAME, labels)


def main() -> None:
    from regwatch.platform import config
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config.validate_required()
    config.require_langfuse()
    ensure_prompts()


if __name__ == "__main__":
    main()
