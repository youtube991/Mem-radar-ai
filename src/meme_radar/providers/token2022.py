"""Conservative parser for Token-2022 mint extension TLV data.

This module is read-only. It decodes only documented mint extension fields and
keeps malformed, unknown, or opaque extensions explicitly unreviewed.
"""
from __future__ import annotations

from typing import Any

# Token-2022 ExtensionType discriminants from the SPL Token interface.
EXTENSION_NAMES = {
    1: "transfer_fee_config",
    2: "transfer_fee_amount",
    3: "mint_close_authority",
    4: "confidential_transfer_mint",
    5: "confidential_transfer_account",
    6: "default_account_state",
    7: "immutable_owner",
    8: "memo_transfer",
    9: "non_transferable",
    10: "interest_bearing_config",
    11: "cpi_guard",
    12: "permanent_delegate",
    13: "non_transferable_account",
    14: "transfer_hook",
    15: "transfer_hook_account",
    16: "confidential_transfer_fee_config",
    17: "confidential_transfer_fee_amount",
    18: "metadata_pointer",
    19: "token_metadata",
    20: "group_pointer",
    21: "token_group",
    22: "group_member_pointer",
    23: "token_group_member",
    24: "confidential_mint_burn",
    25: "scaled_ui_amount",
    26: "pausable_config",
    27: "pausable_account",
    28: "permissioned_burn",
}

ACCOUNT_ONLY_EXTENSIONS = {
    "transfer_fee_amount",
    "confidential_transfer_account",
    "immutable_owner",
    "memo_transfer",
    "cpi_guard",
    "non_transferable_account",
    "transfer_hook_account",
    "confidential_transfer_fee_amount",
    "pausable_account",
}

# These extensions can directly affect whether/how tokens can be transferred
# or sold, or contain opaque transfer logic. They require explicit review.
# Extensions whose semantic fields are decoded below. Any other recognized
# mint extension is still reported, but cannot count as a completed review.
DECODED_MINT_EXTENSIONS = {
    "transfer_fee_config",
    "mint_close_authority",
    "default_account_state",
    "non_transferable",
    "permanent_delegate",
    "transfer_hook",
    "pausable_config",
}

SENSITIVE_EXTENSIONS = {
    "transfer_fee_config",
    "confidential_transfer_mint",
    "default_account_state",
    "non_transferable",
    "permanent_delegate",
    "transfer_hook",
    "confidential_transfer_fee_config",
    "confidential_mint_burn",
    "scaled_ui_amount",
    "pausable_config",
    "pausable_account",
    "permissioned_burn",
    "mint_close_authority",
    "interest_bearing_config",
}


def _pubkey_present(value: bytes) -> bool:
    return len(value) == 32 and any(value)


def _read_u64(value: bytes) -> int:
    if len(value) != 8:
        raise ValueError("Token-2022 u64 field has an invalid length")
    return int.from_bytes(value, "little")


def _parse_transfer_fee(value: bytes) -> dict[str, Any]:
    # TransferFeeConfig is 108 bytes: two optional authorities, withheld
    # amount, then older/newer epoch + max fee + basis-points configurations.
    if len(value) != 108:
        raise ValueError("Token-2022 TransferFeeConfig must be 108 bytes")
    return {
        "config_authority_present": _pubkey_present(value[0:32]),
        "withdraw_authority_present": _pubkey_present(value[32:64]),
        "withheld_amount_raw": _read_u64(value[64:72]),
        "older": {
            "epoch": _read_u64(value[72:80]),
            "maximum_fee_raw": _read_u64(value[80:88]),
            "basis_points": int.from_bytes(value[88:90], "little"),
        },
        "newer": {
            "epoch": _read_u64(value[90:98]),
            "maximum_fee_raw": _read_u64(value[98:106]),
            "basis_points": int.from_bytes(value[106:108], "little"),
        },
    }


def _parse_extensions(data: bytes) -> list[tuple[int, bytes]]:
    """Parse TLV entries after the Token-2022 mint account-type byte."""
    offset = 166
    entries: list[tuple[int, bytes]] = []
    seen: set[int] = set()
    while offset < len(data):
        # Account allocation can contain zero padding after the last TLV.
        if not any(data[offset:]):
            break
        if len(data) - offset < 4:
            raise ValueError("Token-2022 extension TLV header is truncated")
        extension_type = int.from_bytes(data[offset:offset + 2], "little")
        length = int.from_bytes(data[offset + 2:offset + 4], "little")
        offset += 4
        if extension_type == 0:
            raise ValueError("Token-2022 TLV contains an uninitialized extension entry")
        if extension_type in seen:
            raise ValueError("Token-2022 TLV contains a duplicate extension type")
        end = offset + length
        if end > len(data):
            raise ValueError("Token-2022 extension TLV value is truncated")
        entries.append((extension_type, data[offset:end]))
        seen.add(extension_type)
        offset = end
    return entries


def decode_mint_extensions(data: bytes) -> dict[str, Any]:
    """Decode known Token-2022 mint extensions without treating unknown as safe.

    The caller must pass the complete mint account bytes. For mints without
    extensions, the base 82-byte layout or padded layout with no extension
    account type is accepted and reported as having no extensions.
    """
    if not isinstance(data, bytes) or len(data) < 82:
        raise ValueError("Token-2022 mint data is shorter than the base mint layout")

    result: dict[str, Any] = {
        "extensions_present": False,
        "extensions_reviewed": True,
        "extension_names": [],
        "unknown_extension_types": [],
        "sensitive_extensions": [],
        "unsupported_extensions": [],
        "transfer_fee_config": None,
        "default_account_state": None,
        "non_transferable": False,
        "permanent_delegate_present": False,
        "transfer_hook_present": False,
        "transfer_hook_program_id_present": False,
        "pausable_config": None,
        "mint_close_authority_present": False,
        "unexpected_account_extensions": [],
    }
    if len(data) <= 165 or data[165] != 1:
        # Do not interpret arbitrary trailing bytes as extension TLV.
        if len(data) > 166 and any(data[166:]):
            result["extensions_reviewed"] = False
            result["parse_warning"] = "Unexpected trailing bytes without a Mint account-type marker"
        return result

    entries = _parse_extensions(data)
    result["extensions_present"] = bool(entries)
    names: list[str] = []
    unknown: list[int] = []
    sensitive: list[str] = []
    unsupported: list[str] = []

    for extension_type, value in entries:
        name = EXTENSION_NAMES.get(extension_type)
        if name is None:
            unknown.append(extension_type)
            continue
        names.append(name)
        if name not in DECODED_MINT_EXTENSIONS and name not in ACCOUNT_ONLY_EXTENSIONS:
            unsupported.append(name)
        if name in SENSITIVE_EXTENSIONS:
            sensitive.append(name)
        if name in ACCOUNT_ONLY_EXTENSIONS:
            result["unexpected_account_extensions"].append(name)
            continue

        if name == "transfer_fee_config":
            result["transfer_fee_config"] = _parse_transfer_fee(value)
        elif name == "default_account_state":
            if len(value) != 1 or value[0] not in {1, 2}:
                raise ValueError("Token-2022 DefaultAccountState has an invalid value")
            result["default_account_state"] = (
                "initialized" if value[0] == 1 else "frozen"
            )
        elif name == "non_transferable":
            if value:
                raise ValueError("Token-2022 NonTransferable extension must be empty")
            result["non_transferable"] = True
        elif name == "permanent_delegate":
            if len(value) != 32:
                raise ValueError("Token-2022 PermanentDelegate must be 32 bytes")
            result["permanent_delegate_present"] = _pubkey_present(value)
        elif name == "transfer_hook":
            if len(value) != 64:
                raise ValueError("Token-2022 TransferHook must be 64 bytes")
            result["transfer_hook_present"] = True
            result["transfer_hook_program_id_present"] = _pubkey_present(value[32:64])
        elif name == "pausable_config":
            if len(value) != 33 or value[32] not in {0, 1}:
                raise ValueError("Token-2022 PausableConfig has an invalid layout")
            result["pausable_config"] = {
                "authority_present": _pubkey_present(value[:32]),
                "paused": bool(value[32]),
            }
        elif name == "mint_close_authority":
            if len(value) != 32:
                raise ValueError("Token-2022 MintCloseAuthority must be 32 bytes")
            result["mint_close_authority_present"] = _pubkey_present(value)

    result["extension_names"] = names
    result["unknown_extension_types"] = unknown
    result["sensitive_extensions"] = sensitive
    result["unsupported_extensions"] = unsupported
    result["extensions_reviewed"] = (
        not unknown and not sensitive and not unsupported
        and not result["unexpected_account_extensions"]
    )
    if unknown:
        result["parse_warning"] = "Unknown Token-2022 extension types are present"
    elif sensitive:
        result["parse_warning"] = "Sensitive Token-2022 extensions require simulation or manual review"
    elif unsupported:
        result["parse_warning"] = "Recognized Token-2022 extensions are not semantically decoded"
    return result
