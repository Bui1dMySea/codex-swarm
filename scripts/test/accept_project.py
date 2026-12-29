"""Print an opt-in project plan for a sandbox-only, synthetic requirement."""

from real_pytest import FILES, PYTEST, SRC
import json

checks = """from tools.data_process.standardize.schema import normalize_label, normalize_label_ternary
from tools.data_process.standardize.convert_messages import message_to_pair

def test_new_alias():
    assert normalize_label_ternary("  部分相同  ") == "部分原题"
    assert normalize_label("部分相同") is None

def test_message_opt_in():
    for label in ["部分相同","部分原题","原题","非原题"]:
        msg={"images":["q.png","c.png"],"messages":[{"content":label}]}
        pair=message_to_pair(msg,source_file="example",ternary=True)
        assert pair["label"] == ("部分原题" if label=="部分相同" else label)
        assert pair["label_raw"] == label

def test_legacy_behavior():
    msg={"images":["q.png","c.png"],"messages":[{"content":"部分相同"}]}
    assert message_to_pair(msg,source_file="example")["label"] is None
"""
print(
    json.dumps(
        dict(
            mode="project",
            title="V3 自主开发验收 · 三分类标签兼容",
            task=(
                "这是独立副本的模拟新需求，完成两处兼容改造。请自主列文件，搜索并读取两个模块代码。"
                "先只为三分类标签归一化增加别名“部分相同”，映射到“部分原题”，二分类保持原样。完成第一处后先 run_tests 做分层验证。"
                "再根据反馈为 message_to_pair 增加可选 ternary=True 模式，默认完全兼容，保留 label_raw。"
                "不要改动测试，收尾前检查实际差异并跑通全部用例。"
            ),
            project=dict(
                include=FILES,
                tests=PYTEST,
                write=[SRC + "schema.py", SRC + "convert_messages.py"],
                acceptance={"test/test_v3_contract.py": checks},
            ),
        ),
        ensure_ascii=False,
    )
)
