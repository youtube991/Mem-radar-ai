from meme_radar.providers.token2022 import decode_mint_extensions


def _mint_with_extensions(*entries):
    base = bytearray(166)
    base[44] = 6
    base[45] = 1
    base[165] = 1
    for extension_type, value in entries:
        base.extend(extension_type.to_bytes(2, "little"))
        base.extend(len(value).to_bytes(2, "little"))
        base.extend(value)
    return bytes(base)


def _assert_raises(expected, callback):
    try:
        callback()
    except ValueError as exc:
        assert expected in str(exc)
    else:
        raise AssertionError("expected ValueError was not raised")


def test_no_extension_mint_is_reviewed_without_extension_claims():
    report = decode_mint_extensions(bytes(82))
    assert report["extensions_present"] is False
    assert report["extensions_reviewed"] is True


def test_transfer_fee_configuration_decodes_old_and_new_fee_schedules():
    fee = bytearray(108)
    fee[72:80] = (10).to_bytes(8, "little")
    fee[80:88] = (500).to_bytes(8, "little")
    fee[88:90] = (250).to_bytes(2, "little")
    fee[90:98] = (20).to_bytes(8, "little")
    fee[98:106] = (900).to_bytes(8, "little")
    fee[106:108] = (500).to_bytes(2, "little")
    report = decode_mint_extensions(_mint_with_extensions((1, bytes(fee))))
    assert report["transfer_fee_config"]["older"]["basis_points"] == 250
    assert report["transfer_fee_config"]["newer"]["basis_points"] == 500
    assert report["extensions_reviewed"] is False
    assert "transfer_fee_config" in report["sensitive_extensions"]


def test_frozen_default_state_and_non_transferable_are_flagged():
    report = decode_mint_extensions(
        _mint_with_extensions((6, b"\x02"), (9, b""))
    )
    assert report["default_account_state"] == "frozen"
    assert report["non_transferable"] is True
    assert report["extensions_reviewed"] is False


def test_permanent_delegate_transfer_hook_and_pausable_are_detected():
    report = decode_mint_extensions(
        _mint_with_extensions(
            (12, b"\x03" * 32),
            (14, b"\x00" * 32 + b"\x04" * 32),
            (26, b"\x05" * 32 + b"\x01"),
        )
    )
    assert report["permanent_delegate_present"] is True
    assert report["transfer_hook_present"] is True
    assert report["transfer_hook_program_id_present"] is True
    assert report["pausable_config"]["paused"] is True
    assert report["extensions_reviewed"] is False


def test_unknown_extension_is_not_treated_as_reviewed():
    report = decode_mint_extensions(_mint_with_extensions((65000, b"abc")))
    assert report["unknown_extension_types"] == [65000]
    assert report["extensions_reviewed"] is False


def test_duplicate_extension_type_is_rejected():
    _assert_raises(
        "duplicate extension",
        lambda: decode_mint_extensions(_mint_with_extensions((9, b""), (9, b""))),
    )


def test_truncated_tlv_is_rejected():
    _assert_raises(
        "value is truncated",
        lambda: decode_mint_extensions(bytes(165) + b"\x01" + b"\x01\x00\x04\x00x"),
    )


def test_unexpected_trailing_bytes_without_mint_marker_remain_unreviewed():
    report = decode_mint_extensions(bytes(166) + b"\x01\x00\x01\x00x")
    assert report["extensions_reviewed"] is False
    assert "Unexpected trailing bytes" in report["parse_warning"]


def test_account_only_extension_in_mint_is_flagged_for_manual_review():
    report = decode_mint_extensions(_mint_with_extensions((27, b"\x00")))
    assert report["unexpected_account_extensions"] == ["pausable_account"]
    assert report["extensions_reviewed"] is False


def test_confidential_mint_burn_and_permissioned_burn_are_sensitive():
    report = decode_mint_extensions(
        _mint_with_extensions((24, b"\x00" * 8), (28, b"\x00" * 8))
    )
    assert "confidential_mint_burn" in report["sensitive_extensions"]
    assert "permissioned_burn" in report["sensitive_extensions"]
    assert report["extensions_reviewed"] is False


def test_mint_close_and_interest_bearing_extensions_require_review():
    report = decode_mint_extensions(_mint_with_extensions(
        (3, bytes(32)),
        (10, bytes(52)),
    ))
    assert "mint_close_authority" in report["sensitive_extensions"]
    assert "interest_bearing_config" in report["sensitive_extensions"]
    assert report["extensions_reviewed"] is False


def test_latest_extension_discriminants_are_mapped_to_the_correct_names():
    report = decode_mint_extensions(
        _mint_with_extensions(
            (23, b"\x00" * 8),
            (24, b"\x00" * 8),
            (25, b"\x00" * 52),
            (26, b"\x00" * 32 + b"\x01"),
            (27, b""),
            (28, b"\x00" * 8),
        )
    )
    assert report["extension_names"] == [
        "token_group_member",
        "confidential_mint_burn",
        "scaled_ui_amount",
        "pausable_config",
        "pausable_account",
        "permissioned_burn",
    ]
    assert "pausable_config" in report["sensitive_extensions"]
    assert "permissioned_burn" in report["sensitive_extensions"]
    assert report["extensions_reviewed"] is False


def test_all_known_account_only_extensions_are_not_misread_as_mint_extensions():
    account_only_types = (2, 5, 7, 8, 11, 13, 15, 17, 27)
    report = decode_mint_extensions(
        _mint_with_extensions(*((extension_type, b"\x00") for extension_type in account_only_types))
    )
    assert len(report["unexpected_account_extensions"]) == len(account_only_types)
    assert report["extensions_reviewed"] is False
    assert report["unknown_extension_types"] == []


def test_recognized_but_semantically_undecoded_extensions_are_not_reviewed():
    report = decode_mint_extensions(
        _mint_with_extensions(
            (18, b"\\x00" * 64),  # MetadataPointer
            (20, b"\\x00" * 64),  # GroupPointer
            (22, b"\\x00" * 64),  # GroupMemberPointer
        )
    )
    assert report["unknown_extension_types"] == []
    assert report["unsupported_extensions"] == [
        "metadata_pointer",
        "group_pointer",
        "group_member_pointer",
    ]
    assert report["extensions_reviewed"] is False
    assert "not semantically decoded" in report["parse_warning"]
