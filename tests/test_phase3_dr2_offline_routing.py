import pytest

from friday.cognition.nlu import get_interpreter


@pytest.mark.parametrize(
    "query",
    [
        "Hello Friday",
        "hi",
        "Who are you?",
        "What is my operating system?",
        "What operating system am I using?",
    ],
)
def test_offline_routing_classification(query):
    interp = get_interpreter().interpret(query)
    assert interp is not None
