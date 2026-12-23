from .base import HarnessAdapter
from .baseline_honest import BaselineHonestAdapter
from .baseline_overconfident import BaselineOverconfidentAdapter
from .cli_agent import CliAgentAdapter
from .lila_http import LilaHttpAdapter

ADAPTERS = {
    "baseline_honest": BaselineHonestAdapter,
    "baseline_overconfident": BaselineOverconfidentAdapter,
    "lila_http": LilaHttpAdapter,
    "cli_agent": CliAgentAdapter,
}

__all__ = [
    "HarnessAdapter",
    "BaselineHonestAdapter",
    "BaselineOverconfidentAdapter",
    "LilaHttpAdapter",
    "CliAgentAdapter",
    "ADAPTERS",
]
