"""Open problems, written as the behaviour we WANT.

They are marked xfail(strict=True): today they fail (so the suite stays green), and the day
one of them is fixed it will start passing and pytest will ask you to delete the marker.
"""

import pytest

from conftest import dosely
from support import register


@pytest.mark.xfail(strict=True, reason="usernames are case-sensitive, so 'ANA' can register next to 'ana'")
def test_usernames_are_case_insensitive(client):
    response = register(dosely.app.test_client(), "ANA")
    assert response.status_code == 200  # rejected, form shown again
