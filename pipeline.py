"""
Main pipeline orchestrator for GTM data processing.
"""
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from enricher import Enricher
from experiment import ExperimentAssigner
from router import LeadRouter
from scorer import ICPScorer
from webhook import WebhookClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def _normalize_domain(domain: str) -> str:
    """Normalize domain for deduplication (lowercase, strip)."""
    return (domain or "").lower().strip()


def _normalize_name_for_similarity(name: str) -> str:
    """Normalize firm name for similarity comparison."""
    if not name:
        return ""
    s = name.lower()
    s = re.sub(r"\b(llp|llc|lp|pllc|& co\.?|partners?|associates?|group|legal)\b", "", s)
    s = re.sub(r"[&\.,]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _is_duplicate(firm: Dict[str, Any], seen_domains: set, seen_names: Dict[str, str]) -> bool:
    """
    Check if firm is a duplicate based on domain and name similarity.
    Returns True if we should skip this firm.
    """
    domain = _normalize_domain(firm.get("domain", ""))
    if not domain:
        return False

    if domain in seen_domains:
        return True

    name_norm = _normalize_name_for_similarity(firm.get("name", ""))
    if name_norm and name_norm in seen_names:
        other_domain = seen_names[name_norm]
        if domain == other_domain:
            return True

    seen_domains.add(domain)
    if name_norm:
        seen_names[name_norm] = domain
    return False


def run_pipeline(config_path: str) -> Dict[str, Any]:
    """
    Run the complete GTM data pipeline.

    Args:
        config_path: Path to YAML configuration file

    Returns:
        Pipeline results with counts and summary
    """
    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")

    with open(config_path) as f:
        config = yaml.safe_load(f)

    apis = config.get("apis", {})
    enrichment_cfg = apis.get("enrichment", {})
    pipeline_cfg = config.get("pipeline", {})

    enricher = Enricher(
        base_url=enrichment_cfg.get("base_url", "http://localhost:8000"),
        timeout=enrichment_cfg.get("timeout", 30),
        max_retries=enrichment_cfg.get("max_retries", 3),
    )
    scorer = ICPScorer(config)
    router = LeadRouter(config)
    experiment_assigner = ExperimentAssigner(config)
    webhook_client = WebhookClient(config)

    per_page = pipeline_cfg.get("batch_size", 50)
    all_firms: List[Dict[str, Any]] = []
    page = 1

    # 1. Fetch all firms (paginated)
    logger.info("Fetching firms from API...")
    while True:
        resp = enricher.fetch_firms_page(page=page, per_page=per_page)
        if resp is None:
            logger.error("Failed to fetch firms page %d", page)
            break
        items = resp.get("items", [])
        if not items:
            break
        all_firms.extend(items)
        total_pages = resp.get("total_pages", 1)
        if page >= total_pages:
            break
        page += 1

    logger.info("Fetched %d firms", len(all_firms))

    # 2. Enrich each firm, deduplicate, score, route, assign, webhook
    seen_domains: set = set()
    seen_names: Dict[str, str] = {}
    results: List[Dict[str, Any]] = []
    stats = {
        "fetched": len(all_firms),
        "duplicates_skipped": 0,
        "enrichment_failed": 0,
        "high_priority": 0,
        "nurture": 0,
        "disqualified": 0,
        "webhook_crm_ok": 0,
        "webhook_crm_fail": 0,
        "webhook_email_ok": 0,
        "webhook_email_fail": 0,
    }

    for firm_basic in all_firms:
        firm_id = firm_basic.get("id", "")
        domain = firm_basic.get("domain", "")

        # Deduplication: check before enrichment to save API calls
        if _is_duplicate(firm_basic, seen_domains, seen_names):
            stats["duplicates_skipped"] += 1
            continue

        # Enrich
        firmographic = enricher.fetch_firmographic(firm_id)
        contact = enricher.fetch_contact(firm_id)

        if firmographic is None:
            stats["enrichment_failed"] += 1
            continue

        # Merge into enriched firm record
        firm = {**firm_basic, **firmographic}
        if contact:
            firm["contact"] = contact

        # Score and route
        score = scorer.score(firm)
        route = router.route(firm, score)

        if route == "high_priority":
            stats["high_priority"] += 1
        elif route == "nurture":
            stats["nurture"] += 1
        else:
            stats["disqualified"] += 1

        # Only fire webhooks for qualified leads (high_priority, nurture)
        if route in ("high_priority", "nurture"):
            variant = experiment_assigner.assign_variant(firm_id)
            experiments_cfg = config.get("experiments", {})
            variants_cfg = experiments_cfg.get("email_variants", {})
            variant_cfg = variants_cfg.get(variant, {})

            lead_payload = {
                "firm_id": firm_id,
                "firm_name": firm.get("name"),
                "domain": domain,
                "score": score,
                "route": route,
                "contact": contact,
                "firmographic": firmographic,
            }

            campaign_payload = {
                "firm_id": firm_id,
                "variant": variant,
                "subject": variant_cfg.get("subject", ""),
                "route": route,
            }

            if webhook_client.fire_crm(lead_payload):
                stats["webhook_crm_ok"] += 1
            else:
                stats["webhook_crm_fail"] += 1

            if webhook_client.fire_email(campaign_payload):
                stats["webhook_email_ok"] += 1
            else:
                stats["webhook_email_fail"] += 1

        results.append({
            "firm_id": firm_id,
            "name": firm.get("name"),
            "domain": domain,
            "score": score,
            "route": route,
        })

    logger.info(
        "Pipeline complete: %d processed, %d duplicates skipped, %d enrichment failed",
        len(results),
        stats["duplicates_skipped"],
        stats["enrichment_failed"],
    )
    logger.info(
        "Routing: %d high_priority, %d nurture, %d disqualified",
        stats["high_priority"],
        stats["nurture"],
        stats["disqualified"],
    )
    logger.info(
        "Webhooks: CRM %d ok / %d fail, Email %d ok / %d fail",
        stats["webhook_crm_ok"],
        stats["webhook_crm_fail"],
        stats["webhook_email_ok"],
        stats["webhook_email_fail"],
    )

    return {
        "stats": stats,
        "results": results,
    }


if __name__ == "__main__":
    config_path = "config.yaml"
    if len(sys.argv) > 1:
        config_path = sys.argv[1]
    run_pipeline(config_path)
