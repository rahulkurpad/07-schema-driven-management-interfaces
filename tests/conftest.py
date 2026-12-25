import pytest

from schemaui.models import DOMAINS


@pytest.fixture(params=sorted(DOMAINS))
def model(request):
    return DOMAINS[request.param]()
