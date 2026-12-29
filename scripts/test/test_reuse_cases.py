"""Regression cases delivered by the self-iteration team, using production imports."""

from workspace import select, source_text
from workflow import event_key


def test_select_copy_and_withdrawn():
    items = {
        "b": [
            {
                "name": "b",
                "version": 1,
                "kind": "template",
                "text": "模板",
                "withdrawn": False,
            }
        ],
        "a": [
            {
                "name": "a",
                "version": 1,
                "kind": "artifact",
                "text": "旧",
                "withdrawn": False,
            },
            {
                "name": "a",
                "version": 2,
                "kind": "artifact",
                "text": "新",
                "withdrawn": False,
            },
        ],
    }
    got = select(items, ["b@1", "a@2"])
    assert [(x["name"], x["text"]) for x in got] == [("b", "模板"), ("a", "新")]
    got[0]["text"] = got[1]["text"] = "改"
    assert items["b"][0]["text"] == "模板" and items["a"][1]["text"] == "新"
    items["a"][1]["withdrawn"] = True
    try:
        select(items, ["a@2"])
    except ValueError:
        pass
    else:
        assert False, "撤回版本未被拒绝"


def test_source_text_release_boundary():
    ok = {
        "closure": {"terminal": True, "action": "complete"},
        "agents": {"lead": {"owner": None, "result": "已核验结论"}},
    }
    assert source_text(ok, "lead") == "已核验结论"
    blocked = {
        "closure": {"terminal": False, "action": "complete"},
        "agents": {"lead": {"owner": None, "result": "不应发布"}},
    }
    try:
        source_text(blocked, "lead")
        assert False
    except ValueError:
        pass


def test_materials():
    c = {"created": 0, "spec": {"trigger": {"type": "manual"}}}
    e = {"type": "manual", "id": "x"}
    assert event_key(c, e, 0) == event_key(c, e, 0) == "x"
    v = {"name": "a", "version": 1, "kind": "artifact", "text": "t"}
    g = select({"a": [v]}, ["a@1"])
    assert g[0]["text"] == "t" and g[0] is not v
    s = {
        "closure": {"terminal": True, "action": "complete"},
        "agents": {"x": {"owner": None, "result": "r"}},
    }
    assert source_text(s, "x") == "r"
    for f in (
        lambda: event_key(c, {**e, "authorized": True}, 0),
        lambda: select({"a": [{**v, "withdrawn": True}]}, ["a@1"]),
        lambda: source_text({**s, "closure": {"terminal": False}}, "x"),
    ):
        try:
            f()
            assert False
        except ValueError:
            pass
