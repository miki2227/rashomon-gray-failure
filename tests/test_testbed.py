import pytest

from testbed.analyze import Window


def _call(start, duration, code, trace, outbound=False, flags="-"):
    cluster = "outbound|80||rates" if outbound else "inbound|80||"
    return [start, duration, code, None, flags, "/order", cluster, "10.0.0.2:80",
            "child" if outbound else "parent", trace, None, 0, None, None]


def _window(rows):
    return Window(dict(t0=0, t1=30, short={"a": "a", "b": "b"}, logs={"a": rows}, pods={
        "a": dict(ip="10.0.0.1", node="n1", app="shop"),
        "b": dict(ip="10.0.0.2", node="n2", app="rates")}))


def test_failed_child_with_broken_trace_has_one_possible_parent():
    parent = _call(1, 10, 500, "order")
    child = _call(1.010, 0, 503, "different", outbound=True)
    w = _window([child, parent])
    assert not list(w.server_tests())
    assert [row[3] for row in w.transport_tests()] == [True]


def test_orphan_does_not_clear_unrelated_server_errors():
    parent = _call(1, 10, 500, "order")
    child = _call(1.004, 1, 503, None, outbound=True)
    other = _call(1.002, 20, 200, "other")
    assert len(list(_window([parent, child, other]).server_tests())) == 2
    for call in (_call(1.004, 1, 200, None, outbound=True),
                 _call(1.004, 30, 503, None, outbound=True),
                 _call(1.004, 1, 0, None, outbound=True, flags="DC")):
        assert next(_window([parent, call]).server_tests())[5]


@pytest.mark.parametrize("flag", ["DC", "DR"])
def test_abandoned_request_without_a_callee_log_is_not_a_failed_path(flag):
    w = _window([_call(1, 7, 0, "order", outbound=True, flags=flag)])
    assert not list(w.transport_tests())
