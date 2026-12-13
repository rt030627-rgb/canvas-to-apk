from c2a.errors import EXIT_BY_PREFIX, EXIT_OVERRIDE, C2AError


def test_exit_code_mapping_covers_all_documented_error_codes():
    documented_codes = [
        "E0001", "E0002", "E0003", "E0004", "E0005", "E0006", "E0007", "E0008",
        "E0101", "E0102", "E0103", "E0104", "E0105", "E0106", "E0107", "E0108", "E0109", "E0110",
        "E0201", "E0202", "E0203", "E0204", "E0205", "E0206", "E0207",
        "E0301", "E0302", "E0303",
        "E0401", "E0402", "E0403", "E0404", "E0405", "E0406", "E0407",
        "E0501", "E0502", "E0503", "E0504", "E0505", "E0506",
        "E0601", "E0602", "E0603", "E0701", "E0702", "E0703",
    ]
    assert EXIT_BY_PREFIX == {
        "E00": 2, "E01": 1, "E02": 1, "E03": 1,
        "E04": 3, "E05": 3, "E06": 3, "E07": 1,
    }
    assert EXIT_OVERRIDE == {"E0506": 4}
    for code in documented_codes:
        expected = 4 if code == "E0506" else EXIT_BY_PREFIX[code[:3]]
        assert C2AError(code, "test").exit_code == expected, code


def test_explicit_exit_code_overrides_mapping():
    assert C2AError("E0506", "verify", exit_code=9).exit_code == 9
