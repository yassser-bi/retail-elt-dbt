import pytest

from data_generator.generate_data import generate


@pytest.fixture(scope="session")
def generated_landing(tmp_path_factory):
    out = tmp_path_factory.mktemp("landing")
    generate(out, days=3)
    return out
