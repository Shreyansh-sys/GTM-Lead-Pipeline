# GTM Data Pipeline — Approach and Trade-offs

## Overview

This pipeline ingests law firm data from a mock API, enriches it with firmographic and contact details, deduplicates, scores against an ideal customer profile (ICP), routes leads, assigns A/B experiment variants, and fires webhooks to CRM and email systems.

## Approach

### 1. API Integration and Retry Logic

**Location:** `enricher.py` — `_request_with_retry()`

All API calls use exponential backoff for transient failures:
- **429 (rate limit):** Respects `Retry-After` header; waits and retries.
- **5xx errors:** Exponential backoff (1s, 2s, 4s) up to `max_retries`.
- **Network errors:** Same backoff for timeouts and connection failures.

The mock server enforces 20 requests/minute. A shared rate limiter (`rate_limiter.py`) paces requests at 4s intervals to stay under the limit; retries handle bursts and 500s.

### 2. Schema Normalization

**Location:** `enricher.py` — `fetch_firmographic()`

The firmographic API sometimes returns `lawyer_count` instead of `num_lawyers`. We normalize to `num_lawyers` so downstream logic is consistent. Missing fields (e.g. `region`, `practice_areas`) are handled by the scorer returning 0 for absent data.

### 3. Deduplication

**Location:** `pipeline.py` — `_is_duplicate()`, `_normalize_name_for_similarity()`

Deduplication uses:
- **Domain:** Primary key. Same domain → duplicate (e.g. `bakersterling.com`).
- **Name similarity:** Normalized names (lowercase, suffixes like LLP/Partners removed, punctuation stripped) are compared. Same normalized name + same domain → duplicate.

This catches cases like "Baker & Sterling LLP" vs "Baker Sterling LLP" (same domain) and "Clarke Whitfield" vs "Clarke Whitfield & Partners".

### 4. ICP Scoring

**Location:** `scorer.py` — `score()`, `_score_firm_size()`, `_score_practice_areas()`, `_score_geography()`

Weights from `config.yaml` (firm_size: 0.4, practice_areas: 0.35, geography: 0.25):
- **Firm size:** Linear score within [min_lawyers, max_lawyers]; peak near midpoint.
- **Practice areas:** Overlap with preferred areas; score = overlap / |preferred|.
- **Geography:** Binary: 1.0 if country in preferred regions, else 0.0.

### 5. Lead Routing

**Location:** `router.py` — `route()`

Threshold-based routing:
- `score >= 0.7` → `high_priority`
- `score >= 0.4` → `nurture`
- else → `disqualified`

### 6. Experiment Assignment

**Location:** `experiment.py` — `assign_variant()`

Hash-based deterministic assignment: `SHA256(lead_id) % num_variants`. Same lead always gets the same variant, which is useful for analytics and reproducibility.

### 7. Webhook Delivery

**Location:** `webhook.py` — `_post_with_retry()`, `fire_crm()`, `fire_email()`

Separate methods for CRM (lead payload) and email (campaign payload). Each uses exponential backoff for 429, 5xx, and network errors, with configurable `max_retries`.

## Trade-offs

| Decision | Trade-off |
|----------|-----------|
| Sequential processing | Simpler and respects rate limits; slower than concurrent. With 20 req/min, parallel calls would hit 429 quickly. |
| Domain + name deduplication | Catches obvious duplicates; may miss fuzzy matches (typos, different TLDs). |
| Hash-based experiment assignment | Deterministic and reproducible; not suitable if true randomness is required. |
| No async/await | Synchronous httpx; easier to reason about. Async would help at scale but adds complexity. |
| Partial enrichment failure = skip firm | If firmographic fails after retries, we skip the firm. Alternative: continue with partial data and lower score. |

## What I'd Do Differently With More Time

1. **Concurrency with rate limiting:** Use a token bucket or semaphore to cap concurrent requests while staying under 20/min.
2. **Fuzzy name matching:** Use Levenshtein or Jaro-Winkler for name similarity instead of exact normalized match.
3. **Structured logging:** JSON logs for easier parsing in production.
4. **Idempotency:** Track processed firm IDs to support resumable runs and avoid duplicate webhooks on retries.
5. **Contact validation:** Skip or flag leads with null email and null LinkedIn for nurture vs high_priority routing.
6. **Unit tests:** Tests for scorer, router, deduplication, and retry behavior.
