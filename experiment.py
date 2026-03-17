"""
Experiment assignment system for A/B testing.
"""
import hashlib
from typing import Dict, Any


class ExperimentAssigner:
    """Assigns leads to experiment variants with deterministic randomization."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize experiment assigner with configuration.

        Args:
            config: Experiment configuration with email_variants (variant_a, variant_b)
        """
        self.config = config
        experiments = config.get("experiments", config)
        variants = experiments.get("email_variants", {})
        self.variant_names = list(variants.keys())
        if not self.variant_names:
            self.variant_names = ["variant_a", "variant_b"]

    def assign_variant(self, lead_id: str) -> str:
        """
        Assign a lead to an experiment variant.

        Uses hash-based deterministic assignment for reproducibility:
        same lead_id always gets same variant.

        Args:
            lead_id: Unique lead identifier (e.g. firm_id)

        Returns:
            Experiment variant identifier (e.g. "variant_a" or "variant_b")
        """
        if len(self.variant_names) == 1:
            return self.variant_names[0]

        hash_bytes = hashlib.sha256(lead_id.encode()).digest()
        index = int.from_bytes(hash_bytes[:4], "big") % len(self.variant_names)
        return self.variant_names[index]
