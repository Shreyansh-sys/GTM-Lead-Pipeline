"""
Lead routing system for qualified prospects.
"""
from typing import Dict, Any


class LeadRouter:
    """Routes qualified leads to appropriate sales representatives."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize router with routing configuration.

        Args:
            config: Lead routing configuration with thresholds:
                    high_priority_min, nurture_min (scores)
                    Or routing.thresholds.high_priority, nurture
        """
        self.config = config
        routing = config.get("routing", config)
        thresholds = routing.get("thresholds", {})

        self.high_priority_min = thresholds.get("high_priority", 0.7)
        self.nurture_min = thresholds.get("nurture", 0.4)

    def route(self, firm: Dict[str, Any], score: float) -> str:
        """
        Route a qualified lead based on score and firm data.

        Args:
            firm: Firm data (unused for threshold-based routing; available for extensions)
            score: ICP score between 0.0 and 1.0

        Returns:
            Route category: "high_priority", "nurture", or "disqualified"
        """
        if score >= self.high_priority_min:
            return "high_priority"
        if score >= self.nurture_min:
            return "nurture"
        return "disqualified"
