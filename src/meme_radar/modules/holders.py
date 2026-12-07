"""Read-only holder concentration analysis over supplied snapshots."""

from dataclasses import dataclass
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult


@dataclass(frozen=True, slots=True)
class HolderThresholds:
    top_1_elevated_pct: float = 20.0
    top_5_elevated_pct: float = 50.0
    deployer_elevated_pct: float = 10.0


def _pct(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not 0 <= number <= 100:
        raise ValueError(f"{field} must be between 0 and 100")
    return number


def analyze_holders(
    snapshot: dict[str, Any],
    thresholds: HolderThresholds | None = None,
) -> ModuleResult:
    """Analyze a point-in-time holder snapshot; never fetches wallets or chain data."""
    thresholds = thresholds or HolderThresholds()
    top1 = _pct(snapshot.get("top_1_pct"), "top_1_pct")
    top5 = _pct(snapshot.get("top_5_pct"), "top_5_pct")
    deployer = _pct(snapshot.get("deployer_pct"), "deployer_pct")
    insider = _pct(snapshot.get("known_insider_pct"), "known_insider_pct")
    holder_count_raw = snapshot.get("holder_count")
    holder_count = None
    if holder_count_raw is not None:
        if isinstance(holder_count_raw, bool) or not isinstance(holder_count_raw, int) or holder_count_raw < 0:
            raise ValueError("holder_count must be a non-negative integer")
        holder_count = holder_count_raw

    findings = []
    risk_points = 0
    observed = 0
    checks = [
        ("top_1_pct", top1, top1 is not None and top1 >= thresholds.top_1_elevated_pct, 30),
        ("top_5_pct", top5, top5 is not None and top5 >= thresholds.top_5_elevated_pct, 25),
        ("deployer_pct", deployer, deployer is not None and deployer >= thresholds.deployer_elevated_pct, 30),
        ("known_insider_pct", insider, insider is not None and insider >= 10, 25),
        ("holder_count", holder_count, holder_count is not None and holder_count < 50, 10),
    ]
    for key, value, flagged, points in checks:
        if value is None:
            findings.append({"key": key, "status": "unknown", "value": None})
            continue
        observed += 1
        applied = points if flagged else 0
        risk_points += applied
        findings.append({
            "key": key,
            "status": "concentration_flag" if flagged else "no_flag",
            "value": value,
            "risk_points": applied,
        })

    coverage = observed / len(checks)
    if coverage < 0.6:
        verdict = "insufficient_data"
    elif risk_points >= 50:
        verdict = "high_concentration"
    elif risk_points >= 25:
        verdict = "elevated_concentration"
    else:
        verdict = "no_major_concentration_flag"

    return ModuleResult(
        module="holders",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "risk_score": min(100, risk_points) if observed else None,
            "verdict": verdict,
            "evidence_coverage": round(coverage, 3),
            "holder_count": holder_count,
            "snapshot_at": snapshot.get("snapshot_at"),
            "findings": tuple(findings),
            "disclaimer": "Concentration is a point-in-time signal; labels and wallet clustering may be incomplete.",
        },),
        warnings=("Missing holder evidence is unknown, not proof of decentralization.",) if coverage < 1 else (),
    )
