"""
ICP scoring system for evaluating firm fit.
"""
from typing import Dict, Any, List, Optional


class ICPScorer:
    """Scores firms against ideal customer profile criteria."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize scorer with ICP configuration.

        Args:
            config: ICP scoring configuration with icp_criteria containing
                    firm_size, practice_areas, geography and optional weights
        """
        self.config = config
        icp = config.get("icp_criteria", config)

        # Firm size
        firm_size = icp.get("firm_size", {})
        self.min_lawyers = firm_size.get("min_lawyers", 50)
        self.max_lawyers = firm_size.get("max_lawyers", 500)
        self.firm_size_weight = firm_size.get("weight", 1.0 / 3)

        # Practice areas
        practice_areas = icp.get("practice_areas", {})
        self.preferred_practice_areas = set(
            practice_areas.get("preferred", [])
        )
        self.practice_areas_weight = practice_areas.get("weight", 1.0 / 3)

        # Geography
        geography = icp.get("geography", {})
        self.preferred_regions = set(
            geography.get("preferred_regions", [])
        )
        self.geography_weight = geography.get("weight", 1.0 / 3)

        # Normalize weights to sum to 1.0
        total = self.firm_size_weight + self.practice_areas_weight + self.geography_weight
        if total > 0:
            self.firm_size_weight /= total
            self.practice_areas_weight /= total
            self.geography_weight /= total

    def _score_firm_size(self, num_lawyers: Optional[int]) -> float:
        """Score 0.0-1.0 based on firm size within ideal range."""
        if num_lawyers is None:
            return 0.0
        if num_lawyers < self.min_lawyers or num_lawyers > self.max_lawyers:
            return 0.0
        # Linear score within range; peak at midpoint
        mid = (self.min_lawyers + self.max_lawyers) / 2
        half_range = (self.max_lawyers - self.min_lawyers) / 2
        distance_from_mid = abs(num_lawyers - mid)
        return max(0.0, 1.0 - (distance_from_mid / half_range) * 0.5)

    def _score_practice_areas(self, practice_areas: Optional[List[str]]) -> float:
        """Score 0.0-1.0 based on overlap with preferred practice areas."""
        if not practice_areas:
            return 0.0
        firm_areas = set(practice_areas)
        overlap = len(firm_areas & self.preferred_practice_areas)
        if not self.preferred_practice_areas:
            return 1.0
        return min(1.0, overlap / len(self.preferred_practice_areas))

    def _score_geography(self, country: Optional[str]) -> float:
        """Score 0.0-1.0 if country is in preferred regions."""
        if not country:
            return 0.0
        return 1.0 if country in self.preferred_regions else 0.0

    def score(self, firm: Dict[str, Any]) -> float:
        """
        Calculate ICP score for a firm.

        Args:
            firm: Firm data with enriched information (num_lawyers, practice_areas, country)

        Returns:
            ICP score between 0.0 and 1.0
        """
        num_lawyers = firm.get("num_lawyers")
        practice_areas = firm.get("practice_areas") or []
        country = firm.get("country")

        s_size = self._score_firm_size(num_lawyers)
        s_practice = self._score_practice_areas(practice_areas)
        s_geo = self._score_geography(country)

        return (
            self.firm_size_weight * s_size
            + self.practice_areas_weight * s_practice
            + self.geography_weight * s_geo
        )
