import nz_battery


def test_package_reports_its_version() -> None:
    assert nz_battery.__version__ == "0.1.0"
