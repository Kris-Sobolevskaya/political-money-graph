import pytest

from pipeline.contracts import Contract, SchemaDrift, check_columns, check_field_counts

CONTRACT = Contract(source="example", columns=("ID", "NAME", "AMOUNT"))


def test_matching_columns_are_clean():
    assert check_columns(CONTRACT, ["ID", "NAME", "AMOUNT"]).clean


def test_appended_column_is_reported_not_fatal():
    report = check_columns(CONTRACT, ["ID", "NAME", "AMOUNT", "NEW"])
    assert report.appended_columns == ("NEW",)


@pytest.mark.parametrize(
    "observed",
    [["ID", "NAME"], ["ID", "AMOUNT", "NAME"], ["ID", "FULL_NAME", "AMOUNT"]],
    ids=["missing", "reordered", "renamed"],
)
def test_breaking_column_changes_raise(observed):
    with pytest.raises(SchemaDrift):
        check_columns(CONTRACT, observed)


def test_field_counts_pass():
    check_field_counts(CONTRACT, ["1|A|10\n", "2|B|20\n"])


def test_extra_field_in_row_raises():
    with pytest.raises(SchemaDrift, match="row 2"):
        check_field_counts(CONTRACT, ["1|A|10\n", "2|B|20|x\n"])


def test_empty_download_raises():
    with pytest.raises(SchemaDrift, match="no data rows"):
        check_field_counts(CONTRACT, [])
