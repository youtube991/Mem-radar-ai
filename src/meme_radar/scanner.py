"""Read-only scan orchestration. It never creates transactions or trade orders."""

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

from meme_radar.contracts import ModuleResult
from meme_radar.modules.ranking import rank_candidates
from meme_radar.modules.security import analyze_security
from meme_radar.providers.ai import create_ai_analyzer
from meme_radar.providers.fourmeme import fetch_token_page
from meme_radar.providers.geckoterminal import fetch_new_pools
from meme_radar.providers.goplus import fetch_evm_token_security, fetch_solana_token_security
from meme_radar.providers.honeypot import fetch_honeypot_check
from meme_radar.providers.jupiter import fetch_recent_tokens
from meme_radar.providers.pumpfun_rpc import fetch_recent_creations
from meme_radar.providers.pumpfun_stream_store import fetch_stored_launches
from meme_radar.providers.rugcheck import fetch_rugcheck_summary
from meme_radar.providers.solana_sellability import fetch_jupiter_sell_simulation
from meme_radar.providers.solana_token_risk import inspect_solana_token


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _aware_datetime(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    return value.astimezone(UTC)


_MARKET_FIELDS = {
    "price_usd",
    "liquidity_usd",
    "volume_24h_usd",
    "market_cap_usd",
    "transactions_1h",
    "stats_1h",
    "stats_24h",
    "pool_address",
    "pool_created_at",
}


def _age_minutes(value: Any, now: datetime) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    created = _aware_datetime(value)
    if created is None:
        return None
    age_seconds = (now.astimezone(UTC) - created).total_seconds()
    if age_seconds < -30:
        return None
    return max(0.0, age_seconds / 60)


def _security_snapshot(token: dict[str, Any]) -> dict[str, Any]:
    audit_value = token.get("audit")
    audit = audit_value if isinstance(audit_value, dict) else {}
    evidence_value = token.get("security_evidence")
    evidence = evidence_value if isinstance(evidence_value, dict) else {}
    mint_disabled = audit.get("mintAuthorityDisabled")
    freeze_disabled = audit.get("freezeAuthorityDisabled")
    return {
        "honeypot": evidence.get("honeypot"),
        "sell_enabled": evidence.get("sell_enabled"),
        "mint_authority_present": evidence.get(
            "mint_authority_present",
            not mint_disabled if isinstance(mint_disabled, bool) else None,
        ),
        "freeze_authority_present": evidence.get(
            "freeze_authority_present",
            not freeze_disabled if isinstance(freeze_disabled, bool) else None,
        ),
        "lp_locked": evidence.get("lp_locked"),
        "top_holder_pct": evidence.get("top_holder_pct", audit.get("topHoldersPercentage")),
        "deployer_pct": evidence.get("deployer_pct"),
        "sell_tax_pct": evidence.get("sell_tax_pct"),
        "chain": str(token.get("chain") or "").lower(),
        "solana_mint_inspection_completed": token.get("solana_mint_inspection_completed"),
        "token_program": token.get("token_program"),
        "token_2022_extensions_reviewed": token.get("token_2022_extensions_reviewed"),
        "sell_simulation_success": evidence.get("sell_simulation_success"),
        "evm_contract_flags": evidence.get("evm_contract_flags"),
    }


def _build_candidate(record: dict[str, Any], now: datetime) -> dict[str, Any]:
    tx_value = record.get("transactions_1h")
    stats_value = record.get("stats_1h")
    first_pool_value = record.get("first_pool")
    tx = tx_value if isinstance(tx_value, dict) else {}
    stats = stats_value if isinstance(stats_value, dict) else {}
    first_pool = first_pool_value if isinstance(first_pool_value, dict) else {}
    created_at = record.get("pool_created_at") or first_pool.get("createdAt") or first_pool.get("created_at")
    buys = tx.get("buys", stats.get("numBuys"))
    sells = tx.get("sells", stats.get("numSells"))
    security_evidence = _security_snapshot(record)
    security = analyze_security(security_evidence).items[0]
    observed_dt = _aware_datetime(record.get("market_data_observed_at"))
    quote_age = 999_999.0
    if observed_dt is not None:
        age_seconds = (now.astimezone(UTC) - observed_dt).total_seconds()
        if age_seconds >= -30:
            quote_age = max(0.0, age_seconds)
    return {
        **record,
        "price_usd": _number(record.get("price_usd")),
        "liquidity_usd": _number(record.get("liquidity_usd")),
        "volume_24h_usd": _number(record.get("volume_24h_usd")),
        "buys_1h": _number(buys),
        "sells_1h": _number(sells),
        "age_minutes": _age_minutes(created_at, now),
        "security_risk_score": security.get("risk_score"),
        "sell_tax_pct": _number(security_evidence.get("sell_tax_pct")),
        "security_verdict": security["verdict"],
        "security_evidence_coverage": security["evidence_coverage"],
        "critical_security_passed": security["critical_security_passed"],
        "missing_critical_checks": security["missing_critical_checks"],
        "failed_critical_checks": security["failed_critical_checks"],
        "lp_lock_evidence_passed": security["lp_lock_evidence_passed"],
        "lp_lock_evidence_scope": record.get("goplus_lp_lock_scope") or "unknown",
        "quote_age_seconds": quote_age,
    }


def scan_once(
    providers: dict[str, Callable[[], ModuleResult]] | None = None,
    limit_per_provider: int = 20,
) -> dict[str, Any]:
    """Query read-only sources concurrently and return a discovery feed plus qualified ranks."""
    if not 1 <= limit_per_provider <= 100:
        raise ValueError("limit_per_provider must be between 1 and 100")
    use_live_risk_provider = providers is None
    if providers is None:
        providers = {
            "gecko_solana": lambda: fetch_new_pools("solana", limit_per_provider),
            "gecko_bsc": lambda: fetch_new_pools("bsc", limit_per_provider),
            "gecko_base": lambda: fetch_new_pools("base", limit_per_provider),
            "gecko_eth": lambda: fetch_new_pools("eth", limit_per_provider),
            "jupiter": fetch_recent_tokens,
            "fourmeme": lambda: fetch_token_page(page_size=limit_per_provider),
            "pumpfun_rpc": lambda: fetch_recent_creations(limit=min(limit_per_provider, 5)),
            "pumpfun_stream_store": fetch_stored_launches,
        }
    provider_status: dict[str, dict[str, Any]] = {}
    records: dict[tuple[str, str], dict[str, Any]] = {}
    warnings: list[str] = []
    with ThreadPoolExecutor(max_workers=min(6, len(providers) or 1)) as pool:
        future_map = {
            pool.submit(provider): (name, perf_counter())
            for name, provider in providers.items()
        }
        for future in as_completed(future_map):
            name, submitted_at = future_map[future]
            latency_ms = round((perf_counter() - submitted_at) * 1000, 2)
            checked_at = datetime.now(UTC).isoformat()
            try:
                result = future.result()
                if not isinstance(result, ModuleResult):
                    raise TypeError("provider must return ModuleResult")
                provider_status[name] = {
                    "ok": result.ok,
                    "status": "ok" if result.ok else "degraded",
                    "count": len(result.items),
                    "errors": list(result.errors),
                    "latency_ms": latency_ms,
                    "checked_at": checked_at,
                    "last_success_at": checked_at if result.ok else None,
                }
                warnings.extend(f"{name}: {warning}" for warning in result.warnings)
                for item in result.items:
                    chain = str(item.get("chain") or "").lower()
                    address = str(item.get("address") or "")
                    if not chain or not address:
                        continue
                    key = (chain, address.lower())
                    current = records.setdefault(key, {})
                    source_name = item.get("source") or name
                    if source_name:
                        current.setdefault("sources", []).append(source_name)

                    incoming_market_fields = any(
                        item.get(field) is not None for field in _MARKET_FIELDS
                    )
                    incoming_market_time = _aware_datetime(item.get("observed_at"))
                    current_market_time = _aware_datetime(current.get("market_data_observed_at"))
                    now_utc = datetime.now(UTC)
                    timestamp_is_plausible = (
                        incoming_market_time is not None
                        and (incoming_market_time - now_utc).total_seconds() >= -30
                    )
                    if (
                        incoming_market_fields
                        and timestamp_is_plausible
                        and (
                            current_market_time is None
                            or incoming_market_time >= current_market_time
                        )
                    ):
                        for field in _MARKET_FIELDS:
                            if item.get(field) is not None:
                                current[field] = item[field]
                        current["market_data_observed_at"] = incoming_market_time.isoformat()
                        current["market_data_source"] = source_name

                    for field, value in item.items():
                        if field in _MARKET_FIELDS or field in {"source", "observed_at"}:
                            continue
                        if value is not None and value != {}:
                            current[field] = value
                    if item.get("observed_at") is not None:
                        current["observed_at"] = item["observed_at"]
            except Exception as exc:  # noqa: BLE001 - isolate individual provider failures
                provider_status[name] = {
                    "ok": False,
                    "status": "error",
                    "count": 0,
                    "errors": [str(exc)],
                    "latency_ms": latency_ms,
                    "checked_at": checked_at,
                    "last_success_at": None,
                }
                warnings.append(f"{name}: provider unavailable")

    # Every Solana candidate must have a successful mint-owner/extension inspection
    # before it can pass the security gate. A failed or skipped RPC lookup stays false.
    all_solana_records = [
        record for record in records.values()
        if str(record.get("chain", "")).lower() == "solana" and record.get("address")
    ]
    for record in all_solana_records:
        record["solana_mint_inspection_completed"] = False

    # Enrich a bounded number of Solana candidates with on-chain mint and holder evidence.
    # Public RPC is shared/rate-limited, so keep concurrency and request count conservative.
    solana_records = sorted(
        (
            record for record in records.values()
            if str(record.get("chain", "")).lower() == "solana" and record.get("address")
        ),
        key=lambda record: (
            -(_number(record.get("liquidity_usd")) or 0),
            -(_number(record.get("volume_24h_usd")) or 0),
            str(record.get("address") or ""),
        ),
    )[:3] if use_live_risk_provider else []
    risk_ok = 0
    risk_errors = 0
    with ThreadPoolExecutor(max_workers=1) as pool:
        risk_futures = {
            pool.submit(
                inspect_solana_token,
                record["address"],
                record.get("creator"),
            ): record
            for record in solana_records
        }
        for future in as_completed(risk_futures):
            record = risk_futures[future]
            try:
                result = future.result()
                if result.ok and result.items:
                    record.update(result.items[0])
                    record["solana_mint_inspection_completed"] = True
                    warnings.extend(result.warnings)
                    risk_ok += 1
                else:
                    risk_errors += 1
            except Exception:  # noqa: BLE001 - unknown security data remains unknown
                risk_errors += 1
    solana_inspection_incomplete = len(all_solana_records) - risk_ok
    solana_risk_errors = ["One or more token risk lookups failed"] if risk_errors else []
    if solana_inspection_incomplete and not risk_errors:
        solana_risk_errors.append("Some Solana candidates were not inspected and remain excluded")
    if solana_inspection_incomplete:
        warnings.append(
            f"Solana mint inspection incomplete for {solana_inspection_incomplete} candidate(s); those candidates are excluded from ranking."
        )
    provider_status["solana_token_risk"] = {
        "ok": solana_inspection_incomplete == 0,
        "status": "ok" if solana_inspection_incomplete == 0 else "partial",
        "count": risk_ok,
        "errors": solana_risk_errors,
        "discovered": len(all_solana_records),
        "attempted": len(solana_records),
        "not_inspected_or_failed": solana_inspection_incomplete,
        "scope": "mint authorities, sampled holders and Token-2022 extensions; at most three Solana candidates inspected per scan; honeypot and verified LP lock remain unknown",
    }

    # RugCheck adds independent risk context. Its LP percentage is never
    # promoted to a verified lock boolean; missing or cached data stays unknown.
    rugcheck_records = solana_records[:3]
    rugcheck_ok = 0
    rugcheck_errors = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        rugcheck_futures = {
            pool.submit(fetch_rugcheck_summary, record["address"]): record
            for record in rugcheck_records
        }
        for future in as_completed(rugcheck_futures):
            record = rugcheck_futures[future]
            try:
                result = future.result()
                if result.ok and result.items:
                    evidence_item = result.items[0]
                    record.update({
                        key: value for key, value in evidence_item.items()
                        if key != "security_evidence"
                    })
                    record["security_evidence"] = {
                        **(record.get("security_evidence") or {}),
                        **(evidence_item.get("security_evidence") or {}),
                    }
                    record["security_evidence_sources"] = {
                        **(record.get("security_evidence_sources") or {}),
                        **(evidence_item.get("security_evidence_sources") or {}),
                    }
                    rugcheck_ok += 1
                    warnings.extend(result.warnings)
                else:
                    rugcheck_errors += 1
            except Exception:  # noqa: BLE001 - provider failure leaves LP lock unknown
                rugcheck_errors += 1
    provider_status["rugcheck"] = {
        "ok": rugcheck_errors == 0,
        "count": rugcheck_ok,
        "errors": ["One or more RugCheck summary lookups failed"] if rugcheck_errors else [],
        "attempted": len(rugcheck_records),
        "scope": "third-party risk score and reported LP percentage; not independent LP-lock proof",
    }

    # Jupiter /order with a public top-holder address returns an unsigned
    # transaction. Simulate it with sigVerify=false and replaceRecentBlockhash;
    # never sign, submit, or broadcast it. Probe at most one token per scan.
    sell_simulation_record = next(
        (
            record for record in solana_records
            if isinstance(record.get("token_decimals"), int)
            and not isinstance(record.get("token_decimals"), bool)
            and 0 <= record["token_decimals"] <= 18
            and isinstance(record.get("largest_holder_wallet"), str)
            and isinstance(record.get("largest_holder_token_amount_raw"), int)
            and record["largest_holder_token_amount_raw"] > 0
        ),
        None,
    )
    sell_simulation_ok = 0
    sell_simulation_errors = 0
    sell_simulation_attempted = 0
    if sell_simulation_record is not None:
        sell_simulation_attempted = 1
        one_token_raw = 10 ** sell_simulation_record["token_decimals"]
        holder_probe_raw = max(
            1,
            sell_simulation_record["largest_holder_token_amount_raw"] // 100,
        )
        probe_amount_raw = min(one_token_raw, holder_probe_raw)
        try:
            result = fetch_jupiter_sell_simulation(
                sell_simulation_record["address"],
                probe_amount_raw,
                sell_simulation_record["largest_holder_wallet"],
            )
            if result.ok and result.items:
                evidence_item = result.items[0]
                old_evidence = sell_simulation_record.get("security_evidence") or {}
                new_evidence = evidence_item.get("security_evidence") or {}
                sell_simulation_record["security_evidence"] = {
                    **old_evidence,
                    **{key: value for key, value in new_evidence.items() if value is not None},
                }
                sell_simulation_record["security_evidence_sources"] = {
                    **(sell_simulation_record.get("security_evidence_sources") or {}),
                    **(evidence_item.get("security_evidence_sources") or {}),
                }
                sell_simulation_record.update({
                    key: value for key, value in evidence_item.items()
                    if key not in {"security_evidence", "security_evidence_sources"}
                })
                sell_simulation_ok += 1
                warnings.extend(result.warnings)
            else:
                sell_simulation_errors += 1
        except Exception:  # noqa: BLE001 - simulation failure leaves sellability unknown
            sell_simulation_errors += 1
    provider_status["solana_sell_simulation"] = {
        "ok": sell_simulation_errors == 0,
        "count": sell_simulation_ok,
        "errors": ["Jupiter/Solana sell simulation request failed"] if sell_simulation_errors else [],
        "attempted": sell_simulation_attempted,
        "scope": "one public largest-holder address and probe amount; unsigned transaction; signature verification disabled; never broadcast",
    }

    # Optional GoPlus security intelligence. It is free-tier compatible but
    # requires an operator token; without it the app keeps this source disabled.
    goplus_token = os.getenv("GOPLUS_ACCESS_TOKEN")
    if goplus_token:
        goplus_solana_ok = 0
        goplus_solana_errors = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {
                pool.submit(fetch_solana_token_security, record["address"], goplus_token): record
                for record in solana_records
            }
            for future in as_completed(futures):
                record = futures[future]
                try:
                    result = future.result()
                    if result.ok and result.items:
                        item = result.items[0]
                        old_evidence = record.get("security_evidence") or {}
                        new_evidence = item.get("security_evidence") or {}
                        record["security_evidence"] = {
                            **old_evidence,
                            **{key: value for key, value in new_evidence.items() if value is not None},
                        }
                        record["security_evidence_sources"] = {
                            **(record.get("security_evidence_sources") or {}),
                            **(item.get("security_evidence_sources") or {}),
                        }
                        record.update({
                            key: value for key, value in item.items()
                            if key not in {"security_evidence", "security_evidence_sources"}
                        })
                        goplus_solana_ok += 1
                        warnings.extend(result.warnings)
                    else:
                        goplus_solana_errors += 1
                except Exception:  # noqa: BLE001 - missing third-party data stays unknown
                    goplus_solana_errors += 1
        provider_status["goplus_solana"] = {
            "ok": goplus_solana_errors == 0,
            "count": goplus_solana_ok,
            "errors": ["One or more GoPlus Solana lookups failed"] if goplus_solana_errors else [],
            "attempted": len(solana_records),
            "configured": True,
            "scope": "Solana token authorities, Token-2022 risk flags and top LP-holder sample",
        }
    else:
        provider_status["goplus_solana"] = {
            "ok": True, "count": 0, "errors": [], "attempted": 0,
            "configured": False, "status": "disabled",
            "scope": "GOPLUS_ACCESS_TOKEN required; no request sent",
        }

    # Add bounded, read-only sell simulation evidence for EVM candidates.
    # Honeypot.is currently documents Ethereum, BSC and Base only.
    evm_records = sorted(
        (
            record for record in records.values()
            if str(record.get("chain", "")).lower() in {"eth", "ethereum", "bsc", "bnb", "base"}
            and record.get("address")
        ),
        key=lambda record: (str(record.get("chain")), str(record.get("address"))),
    )[:3]
    evm_ok = 0
    evm_errors = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        evm_futures = {
            pool.submit(
                fetch_honeypot_check,
                str(record.get("chain")),
                record["address"],
                record.get("pool_address"),
            ): record
            for record in evm_records
        }
        for future in as_completed(evm_futures):
            record = evm_futures[future]
            try:
                result = future.result()
                if result.ok and result.items:
                    evidence_item = result.items[0]
                    record["security_evidence"] = {
                        **(record.get("security_evidence") or {}),
                        **(evidence_item.get("security_evidence") or {}),
                    }
                    record["security_evidence_sources"] = {
                        **(record.get("security_evidence_sources") or {}),
                        **(evidence_item.get("security_evidence_sources") or {}),
                    }
                    record["honeypot_simulation_success"] = evidence_item.get("honeypot_simulation_success")
                    record["honeypot_simulation_error"] = evidence_item.get("honeypot_simulation_error")
                    record["honeypot_provider_risk"] = evidence_item.get("honeypot_provider_risk")
                    record["honeypot_evidence_retrieved_at"] = evidence_item.get("honeypot_evidence_retrieved_at")
                    evm_ok += 1
                    warnings.extend(result.warnings)
                else:
                    evm_errors += 1
            except Exception:  # noqa: BLE001 - provider errors leave security evidence unknown
                evm_errors += 1
    if goplus_token:
        goplus_evm_ok = 0
        goplus_evm_errors = 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {
                pool.submit(
                    fetch_evm_token_security,
                    str(record.get("chain")),
                    record["address"],
                    goplus_token,
                ): record
                for record in evm_records
            }
            for future in as_completed(futures):
                record = futures[future]
                try:
                    result = future.result()
                    if result.ok and result.items:
                        item = result.items[0]
                        old_evidence = record.get("security_evidence") or {}
                        new_evidence = item.get("security_evidence") or {}
                        record["security_evidence"] = {
                            **old_evidence,
                            **{key: value for key, value in new_evidence.items() if value is not None},
                        }
                        record["security_evidence_sources"] = {
                            **(record.get("security_evidence_sources") or {}),
                            **(item.get("security_evidence_sources") or {}),
                        }
                        record.update({
                            key: value for key, value in item.items()
                            if key not in {"security_evidence", "security_evidence_sources"}
                        })
                        goplus_evm_ok += 1
                        warnings.extend(result.warnings)
                    else:
                        goplus_evm_errors += 1
                except Exception:  # noqa: BLE001 - provider errors leave evidence unknown
                    goplus_evm_errors += 1
        provider_status["goplus_evm"] = {
            "ok": goplus_evm_errors == 0,
            "count": goplus_evm_ok,
            "errors": ["One or more GoPlus EVM lookups failed"] if goplus_evm_errors else [],
            "attempted": len(evm_records),
            "configured": True,
            "scope": "EVM honeypot/tax flags and top LP-holder sample",
        }
    else:
        provider_status["goplus_evm"] = {
            "ok": True, "count": 0, "errors": [], "attempted": 0,
            "configured": False, "status": "disabled",
            "scope": "GOPLUS_ACCESS_TOKEN required; no request sent",
        }

    provider_status["evm_honeypot"] = {
        "ok": evm_errors == 0,
        "count": evm_ok,
        "errors": ["One or more EVM sellability lookups failed"] if evm_errors else [],
        "attempted": len(evm_records),
        "scope": "Honeypot.is sell simulation for Ethereum, BSC and Base; LP lock is not verified",
    }

    now = datetime.now(UTC)
    watchlist = [_build_candidate(record, now) for record in records.values()]
    for item in watchlist:
        item["sources"] = sorted(set(item.get("sources", [])))
    ranked_result = rank_candidates(watchlist, limit=5)
    ranked = list(ranked_result.items)
    warnings.extend(ranked_result.warnings)

    # Optional AI explanations are disabled until the operator configures credentials.
    # This never changes ranking and never creates trade instructions.
    ai_analyzer = create_ai_analyzer()
    if ai_analyzer is None:
        provider_status["ai_model"] = {
            "ok": True, "count": 0, "errors": [], "status": "disabled",
            "configured": False, "scope": "AI_API_KEY and AI_MODEL required; no model call sent",
        }
    else:
        ai_ok = 0
        ai_errors = 0
        enriched = []
        for candidate in ranked:
            try:
                explanation = ai_analyzer(candidate)
                enriched.append({**candidate, "ai_analysis": explanation})
                ai_ok += 1
            except Exception:  # noqa: BLE001 - model failures must not hide scan results
                enriched.append({**candidate, "ai_analysis": None})
                ai_errors += 1
        ranked = enriched
        provider_status["ai_model"] = {
            "ok": ai_errors == 0, "count": ai_ok,
            "errors": ["One or more AI explanations failed"] if ai_errors else [],
            "configured": True,
        }
    watchlist.sort(key=lambda item: (item.get("age_minutes") is None, item.get("age_minutes") or 0))
    return {
        "scanned_at": now.isoformat(),
        "providers": provider_status,
        "discovered_count": len(watchlist),
        "qualified_count": len(ranked),
        "watchlist": watchlist[:100],
        "top_candidates": ranked,
        "warnings": warnings[:100],
        "execution_mode": "read_only",
        "trading_enabled": False,
    }
