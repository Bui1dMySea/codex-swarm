"""Synthetic studies. No calls, no host jobs and no live run data."""

from copy import deepcopy
import json

import pytest

import pool


def study():
    return pool.initial(
        dict(
            leads=[
                dict(id=k, name=k, goal=k, source="tal", model="flash")
                for k in ("a", "b", "c")
            ],
            seconds=300,
            max_calls=20,
            shared_study=True,
            coordination=1,
        )
    )


def begin(s, k):
    a = s["agents"][k]
    a.update(
        state="running", study_base=pool.study_snapshot(s), cursor=len(s["messages"])
    )


def answer(s, k, text):
    pool.apply(s, k, pool.decode("/done " + text, False))


def test_merge_is_not_invalidation():
    s = study()
    begin(s, "a")
    answer(s, "a", "初始假设")
    begin(s, "a")
    begin(s, "b")
    answer(s, "a", "仍成立的事实，旧解释")
    answer(s, "b", "不同解释")
    assert s["study"]["answer"] == [2, 3]
    begin(s, "c")
    answer(s, "c", "新解释")
    assert s["study"]["answer"] == [4]
    view = pool.shared_view(s, "a")
    assert {r["version"] for r in view["history_refs"]} == {1, 2, 3}
    assert [r["text"] for r in view["answer"]] == ["新解释"]
    before = deepcopy(s["study"])
    n = len(s["messages"])
    begin(s, "c")
    pool.apply(s, "c", pool.decode("/recall v2", False))
    feedback = s["agents"]["c"]["feedback"]
    assert feedback["text"] == "仍成立的事实，旧解释"
    assert feedback["status"] == "historical" and feedback["author"] == "a"
    assert s["study"] == before and len(s["messages"]) == n
    assert s["agents"]["c"]["state"] == "ready"


def test_recall_rejects_private_and_out_of_scope():
    s = study()
    pool.apply(s, "a", pool.decode("/hire helper 【助理】验证", False, shortcuts=True))
    s["agents"]["helper"]["state"] = "sleep"
    pool.mail(s, "a", "b", "private", "send")
    begin(s, "a")
    answer(s, "a", "负责人答复")
    begin(s, "a")
    answer(s, "a", "新答复")
    assert not pool.shared_view(s, "helper").get("history_refs")
    for k, n in (("helper", 1), ("a", 0), ("a", 3), ("a", -1)):
        begin(s, k)
        with pytest.raises(ValueError):
            pool.apply(s, k, dict(action="recall", to="", text=str(n)))
    assert "private" not in json.dumps(pool.shared_view(s, "c"))
    # A corrupt reference must never redirect a lookup to private mail.
    s["study"]["history"][0]["message"] = "2"
    with pytest.raises(ValueError):
        pool.read_revision(s, "a", 1)


def test_long_chain_has_bounded_previews_and_on_demand_access():
    s = study()
    for i in range(100):
        begin(s, "a")
        answer(s, "a", str(i) + "-" * 500 + "end")
    view = pool.shared_view(s, "b")
    assert 0 < len(view["history_refs"]) <= 6
    assert len(json.dumps(view, ensure_ascii=False)) < 2000
    assert pool.read_revision(s, "b", 1)["text"].endswith("end")
    assert pool.read_revision(s, "b", 100)["status"] == "current"


def test_withdrawal_is_author_only_append_only_and_scoped_to_start():
    s = study()
    begin(s, "a")
    answer(s, "a", "旧样本数据")
    begin(s, "b")
    begin(s, "a")
    answer(s, "a", "更正后的新样本")
    with pytest.raises(ValueError):
        pool.apply(s, "b", pool.decode("/recall v2", False))
    before = deepcopy(s["study"]["history"])
    begin(s, "b")
    mark = pool.decode("/withdraw v1 原始样本有误", False)
    with pytest.raises(ValueError):
        pool.apply(s, "b", mark)
    begin(s, "a")
    with pytest.raises(ValueError):
        pool.apply(s, "a", pool.decode("/withdraw v2 当前方案", False))
    pool.apply(s, "a", mark)
    assert before == s["study"]["history"]
    assert pool.read_revision(s, "b", 1)["text"] == "旧样本数据"
    ref = pool.shared_view(s, "b")["history_refs"][0]
    assert (
        ref["status"] == "withdrawn"
        and ref["reason"] == "原始样本有误"
        and "excerpt" not in ref
    )
    with pytest.raises(ValueError):
        pool.apply(s, "a", mark)


def test_no_backfill_for_existing_runs():
    s = study()
    s["study"].pop("recall")
    for k in ("a", "b"):
        begin(s, k)
        answer(s, k, "答复")
    assert "history_refs" not in pool.shared_view(s, "a")
    with pytest.raises(ValueError):
        pool.read_revision(s, "a", 1)


def test_author_views_survive_merge_and_exclude_private_mail():
    s = study()
    s["study"]["compare"] = True
    pool.mail(s, "a", "b", "private", "send")
    begin(s, "a")
    begin(s, "b")
    answer(s, "a", "开头" * 120 + "甲选择延期")
    assert pool.author_views(s, "b") == []
    answer(s, "b", "开头" * 120 + "乙选择缩减")
    begin(s, "c")
    answer(s, "c", "综合结论")
    before = deepcopy(s)
    views = pool.author_views(s, "a")
    assert [v["author"] for v in views] == ["a", "b", "c"]
    assert views[1]["excerpt"].endswith("乙选择缩减")
    assert "excerpt" not in views[2] and views[2]["status"] == "current"
    assert "private" not in json.dumps(views)
    assert not pool.author_views(s, "helper")
    assert s == before
    s["study"].pop("compare")
    assert not pool.author_views(s, "a")


def test_author_views_bound_and_replace_outdated_positions():
    s = study()
    s["study"]["compare"] = True
    for k, text in (("b", "已作废"), ("b", "新" * 8000 + "风险"), ("a", "保留")):
        begin(s, k)
        answer(s, k, text)
    begin(s, "b")
    pool.apply(s, "b", pool.decode("/withdraw v1 纠错", False))
    rows = pool.author_views(s, "c")
    assert [v["version"] for v in rows] == [3, 2]
    assert rows[1]["truncated"] and rows[1]["excerpt"].endswith("风险")
    assert len(rows[1]["excerpt"]) <= 1203
    assert "已作废" not in str(rows)
    s["messages"][1]["to"] = "c"
    with pytest.raises(ValueError):
        pool.author_views(s, "c")


def test_merged_public_positions_reach_review_without_mandatory_chat(tmp_path, monkeypatch):
    from pathlib import Path
    import flow

    monkeypatch.setattr(flow, "RUNS", tmp_path)
    spec = dict(title="review", goal="overall", seconds=600, max_calls=12,
                leads=[dict(id=k, name=k, goal="decision", source="openai", model=pool.astra.MODEL)
                       for k in ("a", "b", "c")])
    path = tmp_path / pool.command(Path.cwd(), spec, action="pause")["id"]
    plan = flow.payload_for(path)["plan"]
    s = pool.read(path)
    s["paused"] = False
    begin(s, "a")
    begin(s, "b")
    answer(s, "a", "甲假设")
    answer(s, "b", "业务背景" * 50 + "先小规模试点")
    begin(s, "c")
    answer(s, "c", "综合判断")
    seen = []

    async def quiet(packet, *args, **kwargs):
        seen.append(packet["study_state"])
        return "/quiet"

    monkeypatch.setattr(pool.astra, "invoke", quiet)
    pool.surface_unseen(s, plan)
    for k in s["surfaced"]:
        begin(s, k)
        s["agents"][k]["turns"] += 1
        op, result = pool.ask(path, plan, s, k)
        assert result is None
        pool.apply(s, k, op)
    assert seen[0]["author_views"][1]["excerpt"].endswith("先小规模试点")
    assert seen[0]["review"]["original_question"] == "decision"
    pool.surface_unseen(s, plan)
    assert pool.settled(s) and s["study"]["answer"] == [3]
    assert len(s["messages"]) == 3 and all(m["kind"] == "handoff" for m in s["messages"])


def test_question_and_response_preserve_existing_handoffs():
    s = study()
    s["study"].update(compare=True, discussion=True)
    for k in "abc":
        begin(s, k)
        answer(s, k, "稿" + k)
    before = deepcopy(s["study"])
    begin(s, "a")
    assert pool.author_views(s, "a")[1]["ask"] == "/ask v2"
    pool.apply(s, "a", pool.decode("/ask v2 这个条件怎么来的？", False))
    question = s["messages"][-1]
    assert question["to"] == "b" and question["about_version"] == 2
    assert s["agents"]["a"]["state"] == "handoff"
    assert s["agents"]["b"]["state"] == "ready" and not pool.settled(s)
    with pytest.raises(ValueError):
        pool.apply(s, "b", pool.decode("/reply 4 未送达", False))
    begin(s, "b")
    pool.apply(s, "b", pool.decode("/reply 4 因为条件有上限", False))
    response = s["messages"][-1]
    assert (response["to"], response["reply_to"], response["about_version"]) == ("a", "4", 2)
    assert s["agents"]["b"]["state"] == "handoff"
    assert "这个条件" not in str(pool.public_work(s, "c"))
    assert "因为条件" not in str(pool.author_views(s, "c"))
    begin(s, "a")
    pool.apply(s, "a", pool.decode("/quiet", False))
    assert pool.settled(s) and s["study"] == before


def test_no_forged_or_future_reference_and_no_mandatory_reply():
    s = study()
    s["study"].update(compare=True, discussion=True)
    begin(s, "a")
    begin(s, "b")
    answer(s, "b", "初稿")
    with pytest.raises(ValueError):
        pool.apply(s, "a", pool.decode("/ask v1 还没看过", False))
    answer(s, "a", "独立方案")
    begin(s, "a")
    for op in ("/ask v2 指向自己", "/reply 1 指向交付"):
        with pytest.raises(ValueError):
            pool.apply(s, "a", pool.decode(op, False))
    pool.apply(s, "a", pool.decode("/ask v1 这里怎么处理？", False))
    begin(s, "c")
    with pytest.raises(ValueError):
        pool.apply(s, "c", pool.decode("/reply 3 非收件人", False))
    assert pool.decode("/ask v2 成员越权", True) is None
    answer(s, "c", "其他意见")
    begin(s, "b")
    pool.apply(s, "b", pool.decode("/quiet", False))
    assert pool.settled(s) and len(s["messages"]) == 4


def test_no_parking_over_unread_or_pending_work():
    s = study()
    s["study"].update(compare=True, discussion=True)
    for k in "ab":
        begin(s, k)
        answer(s, k, "判断" + k)
    begin(s, "a")
    pool.mail(s, "b", "a", "新消息", "send")
    pool.apply(s, "a", pool.decode("/ask v2 为何？", False))
    assert s["agents"]["a"]["state"] == "ready"
    begin(s, "a")
    s["requests"]["3"] = dict(src="a", to="b", kind="propose", stage="open")
    pool.apply(s, "a", pool.decode("/reply 3 具体理由", False))
    assert s["agents"]["a"]["state"] == "ready"


def test_review_packet_routes_questions_and_keeps_third_party_out(tmp_path, monkeypatch):
    from pathlib import Path
    import flow

    monkeypatch.setattr(flow, "RUNS", tmp_path)
    spec = dict(title="review", goal="overall", seconds=600, max_calls=12,
                leads=[dict(id=k, name=k, goal="decision", source="openai", model=pool.astra.MODEL)
                       for k in ("a", "b", "c")])
    path = tmp_path / pool.command(Path.cwd(), spec, action="pause")["id"]
    plan = flow.payload_for(path)["plan"]
    s = pool.read(path)
    s["paused"] = False
    for k in "abc":
        begin(s, k)
        answer(s, k, "draft " + k)

    async def participant(packet, *args, **kwargs):
        views = packet["study_state"]["author_views"]
        own = next(v for v in views if v["author"] == packet["you"])
        assert "ask" not in own
        if packet["you"] == "a":
            return next(v["ask"] for v in views if v["author"] == "b") + " private question"
        if packet["you"] == "b":
            msg = packet["exchanges"][-1]
            assert msg["about_version"] == 2 and msg["text"] == "private question"
            return msg["reply"] + " private answer"
        assert "private question" not in str(packet) and "private answer" not in str(packet)
        return "/quiet"

    monkeypatch.setattr(pool.astra, "invoke", participant)
    for k in "abc":
        begin(s, k)
        s["agents"][k]["turns"] += 1
        op, result = pool.ask(path, plan, s, k)
        assert result is None
        pool.apply(s, k, op)
    assert s["messages"][-1]["reply_to"] == "4"
    assert s["messages"][-1]["to"] == "a"
    assert s["messages"][-1]["about_version"] == 2


def test_review_aligns_public_quotes_without_claiming_disagreement():
    s = study()
    s["study"].update(compare=True, discussion=True)
    for k, text in [
        ("a", "如果样本不足，先继续收集数据。"),
        ("b", "若样本不足，可以暂缓发布。"),
        ("c", "样本不足时，先继续收集数据。" + "样本" * 200),
    ]:
        begin(s, k)
        answer(s, k, text)
    pool.mail(s, "b", "a", "样本不足时，私信绝不引用", "send")
    quotes = pool.related_passages(s, "a", pool.author_views(s, "a"))
    assert [q["author"] for q in quotes] == ["a", "b"]
    assert quotes[1]["ask"] == "/ask v2" and "ask" not in quotes[0]
    assert quotes[1]["quote"] == "若样本不足，可以暂缓发布"
    for q in quotes:
        assert q["quote"] in pool.read_revision(s, "a", q["version"])["text"]
    begin(s, "b")
    answer(s, "b", "补充条件已改变。")
    assert not pool.related_passages(s, "a", pool.author_views(s, "a"))


def test_related_passages_skip_code_duplicates_and_unrelated_material():
    s = study()
    s["study"].update(compare=True, discussion=True)
    for k, text in [
        ("a", "温度超过上限就停机。"),
        ("b", "温度超过上限就停机。\n```\n温度太高不必停机。\n```"),
        ("c", "运输延误需要额外预算。"),
    ]:
        begin(s, k)
        answer(s, k, text)
    for k in "abc":
        assert not pool.related_passages(s, k, pool.author_views(s, k))
