"""Evidence-based, read-only token risk checks. Missing evidence is never treated as safe."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult


@dataclass(frozen=True, slots=True)
class SecurityThresholds:
    elevated_holder_pct: float = 20.0
    elevated_deployer_pct: float = 10.0
    high_tax_pct: float = 10.0


def _number(value: Any, key: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{key} must be numeric, not boolean")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be numeric") from exc
    if not isfinite(parsed):
        raise ValueError(f"{key} must be finite")
    if parsed < 0 or parsed > 100:
        raise ValueError(f"{key} must be between 0 and 100")
    return parsed


def analyze_security(
    evidence: dict[str, Any],
    thresholds: SecurityThresholds | None = None,
) -> ModuleResult:
    """Evaluate supplied evidence only; this module performs no chain/API calls."""
    thresholds = thresholds or SecurityThresholds()
    for name, value in (
        ("elevated_holder_pct", thresholds.elevated_holder_pct),
        ("elevated_deployer_pct", thresholds.elevated_deployer_pct),
        ("high_tax_pct", thresholds.high_tax_pct),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or not 0 <= value <= 100:
            raise ValueError(f"{name} must be a finite number between 0 and 100")
    findings: list[dict[str, Any]] = []
    warnings: list[str] = []
    risk_score = 0
    observed = 0
    is_token_2022 = evidence.get("token_program") == "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
    is_solana = str(evidence.get("chain") or "").lower() == "solana"
    evm_flags_value = evidence.get("evm_contract_flags")
    evm_flags = evm_flags_value if isinstance(evm_flags_value, dict) else {}
    total = 8 + int(is_token_2022) + int(is_solana) + len(evm_flags)

    def add(key: str, value: Any, points: int, bad: bool, detail: str) -> None:
        nonlocal risk_score, observed
        if value is None:
            findings.append({"key": key, "status": "unknown", "risk_points": None, "detail": "Evidence unavailable"})
            return
        observed += 1
        applied = points if bad else 0
        risk_score += applied
        findings.append({
            "key": key,
            "status": "risk" if bad else "no_flag",
            "risk_points": applied,
            "detail": detail,
        })

    honeypot = evidence.get("honeypot")
    if honeypot is not None and type(honeypot) is not bool:
        raise ValueError("honeypot must be true, false, or null")
    sell_simulation_success = evidence.get("sell_simulation_success")
    if sell_simulation_success is not None and type(sell_simulation_success) is not bool:
        raise ValueError("sell_simulation_success must be true, false, or null")
    honeypot_check = honeypot
    if honeypot is None and sell_simulation_success is True:
        honeypot_check = False
    add(
        "honeypot",
        honeypot_check,
        100,
        honeypot_check is True,
        "Sell simulation indicates honeypot"
        if honeypot_check is True
        else "No honeypot flag or successful sell simulation for the tested route",
    )

    sell_enabled = evidence.get("sell_enabled")
    if sell_enabled is not None and type(sell_enabled) is not bool:
        raise ValueError("sell_enabled must be true, false, or null")
    add("sell_enabled", sell_enabled, 100, sell_enabled is False, "Selling is reported disabled" if sell_enabled is False else "Selling is reported enabled")

    mint_authority = evidence.get("mint_authority_present")
    if mint_authority is not None and type(mint_authority) is not bool:
        raise ValueError("mint_authority_present must be true, false, or null")
    add("mint_authority_present", mint_authority, 15, mint_authority is True, "Mint authority remains active" if mint_authority else "No active mint authority reported")

    freeze_authority = evidence.get("freeze_authority_present")
    if freeze_authority is not None and type(freeze_authority) is not bool:
        raise ValueError("freeze_authority_present must be true, false, or null")
    add("freeze_authority_present", freeze_authority, 15, freeze_authority is True, "Freeze authority remains active" if freeze_authority else "No active freeze authority reported")

    lp_locked = evidence.get("lp_locked")
    if lp_locked is not None and type(lp_locked) is not bool:
        raise ValueError("lp_locked must be true, false, or null")
    add("lp_locked", lp_locked, 15, lp_locked is False, "Liquidity is reported unlocked" if lp_locked is False else "Liquidity is reported locked")

    top_holder = _number(evidence.get("top_holder_pct"), "top_holder_pct")
    if top_holder is not None and top_holder > 100:
        raise ValueError("top_holder_pct cannot exceed 100")
    add("top_holder_pct", top_holder, 15, top_holder is not None and top_holder >= thresholds.elevated_holder_pct,
        f"Largest holder share: {top_holder:.2f}%" if top_holder is not None else "")

    deployer = _number(evidence.get("deployer_pct"), "deployer_pct")
    if deployer is not None and deployer > 100:
        raise ValueError("deployer_pct cannot exceed 100")
    add("deployer_pct", deployer, 15, deployer is not None and deployer >= thresholds.elevated_deployer_pct,
        f"Deployer share: {deployer:.2f}%" if deployer is not None else "")

    sell_tax = _number(evidence.get("sell_tax_pct"), "sell_tax_pct")
    if sell_tax is not None and sell_tax > 100:
        raise ValueError("sell_tax_pct cannot exceed 100")
    add("sell_tax_pct", sell_tax, 15, sell_tax is not None and sell_tax > thresholds.high_tax_pct,
        f"Sell tax: {sell_tax:.2f}%" if sell_tax is not None else "")

    evm_flag_risks = {
        "hidden_owner": (25, "Hidden contract owner reported"),
        "owner_change_balance": (30, "Owner can reportedly alter holder balances"),
        "selfdestruct": (25, "Contract exposes self-destruct behavior"),
        "external_call": (15, "Contract can make external calls"),
        "is_blacklisted": (20, "Token supports holder blacklisting"),
        "transfer_pausable": (20, "Token transfers can reportedly be paused"),
        "cannot_buy": (100, "Buying is reported disabled"),
        "trading_cooldown": (10, "Trading cooldown is reported"),
        "anti_whale_modifiable": (10, "Anti-whale limits can reportedly be modified"),
        "slippage_modifiable": (10, "Slippage controls can reportedly be modified"),
        "is_proxy": (10, "Contract uses proxy behavior; implementation/admin risk requires review"),
        "is_open_source": (20, "Contract source is reported not open source"),
    }
    for flag, (points, detail) in evm_flag_risks.items():
        if flag not in evm_flags:
            continue
        value = evm_flags[flag]
        if value is not None and type(value) is not bool:
            raise ValueError(f"evm_contract_flags.{flag} must be true, false, or null")
        add(f"evm_{flag}", value, points, value is True if flag != "is_open_source" else value is False, detail)

    solana_mint_inspection_completed = evidence.get("solana_mint_inspection_completed")
    if is_solana:
        if solana_mint_inspection_completed is not None and type(solana_mint_inspection_completed) is not bool:
            raise ValueError("solana_mint_inspection_completed must be true, false, or null")
        add(
            "solana_mint_inspection_completed",
            solana_mint_inspection_completed,
            100,
            solana_mint_inspection_completed is False,
            "Solana mint owner and extension inspection completed"
            if solana_mint_inspection_completed is True
            else "Solana mint inspection is incomplete",
        )

    token_2022_extensions_reviewed = evidence.get("token_2022_extensions_reviewed")
    if is_token_2022:
        if token_2022_extensions_reviewed is not None and type(token_2022_extensions_reviewed) is not bool:
            raise ValueError("token_2022_extensions_reviewed must be true, false, or null")
        add(
            "token_2022_extensions_reviewed",
            token_2022_extensions_reviewed,
            100,
            token_2022_extensions_reviewed is False,
            "Token-2022 extensions are not fully reviewed"
            if token_2022_extensions_reviewed is False
            else "Token-2022 extension review completed",
        )

    coverage = observed / total
    critical_checks = {
        "honeypot": honeypot is False or sell_simulation_success is True,
        "sell_enabled": sell_enabled is True,
        "lp_locked": lp_locked is True,
    }
    if is_solana:
        critical_checks["solana_mint_inspection_completed"] = solana_mint_inspection_completed is True
    if is_token_2022:
        critical_checks["token_2022_extensions_reviewed"] = token_2022_extensions_reviewed is True
    missing_critical_checks = tuple(
        key for key in critical_checks
        if not critical_checks[key] and evidence.get(key) is None
    )
    failed_critical_checks = tuple(
        key for key in critical_checks
        if not critical_checks[key] and evidence.get(key) is not None
    )
    critical_security_passed = all(critical_checks.values())

    if missing_critical_checks:
        verdict = "insufficient_data"
        warnings.append("Critical sellability and liquidity-control checks are incomplete; candidate must not be ranked.")
    elif coverage < 0.5:
        verdict = "insufficient_data"
        warnings.append("Security evidence coverage is below 50%; do not interpret this as low risk.")
    elif risk_score >= 50:
        verdict = "high_risk"
    elif risk_score >= 20:
        verdict = "elevated_risk"
    else:
        verdict = "no_major_flag_detected"
    if lp_locked is False and verdict not in {"critical_risk", "insufficient_data"}:
        verdict = "elevated_risk"

    if honeypot is True or sell_enabled is False:
        verdict = "critical_risk"
        risk_score = 100

    return ModuleResult(
        module="security",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "risk_score": min(100, risk_score) if observed else None,
            "verdict": verdict,
            "evidence_coverage": round(coverage, 3),
            "observed_checks": observed,
            "total_checks": total,
            "critical_security_passed": critical_security_passed,
            "sell_simulation_success": sell_simulation_success,
            "missing_critical_checks": missing_critical_checks,
            "failed_critical_checks": failed_critical_checks,
            "lp_lock_evidence_passed": lp_locked is True,
            "findings": tuple(findings),
            "disclaimer": "Automated checks can miss malicious behavior; absence of a flag is not proof of safety.",
        },),
        warnings=tuple(warnings),
    )
