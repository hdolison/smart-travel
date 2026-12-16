from app.contracts import ExpertRequest, HistoryMessage
from app.domain.history import complete_turns, recent_complete_history
from app.graph.synthesize import build_synthesis_messages


def test_complete_turns_skips_orphans_blank_and_unanswered_users():
    history = [
        HistoryMessage(role="assistant", content="孤立助手"),
        HistoryMessage(role="user", content="   "),
        HistoryMessage(role="user", content="第一轮未回答"),
        HistoryMessage(role="user", content="第二轮问题"),
        HistoryMessage(role="assistant", content="第二轮回答"),
        HistoryMessage(role="assistant", content="   "),
        HistoryMessage(role="user", content="第三轮问题"),
        HistoryMessage(role="assistant", content="第三轮回答"),
    ]
    turns = complete_turns(history)
    assert [(u.content, a.content) for u, a in turns] == [
        ("第二轮问题", "第二轮回答"),
        ("第三轮问题", "第三轮回答"),
    ]


def test_recent_complete_history_caps_by_messages_without_splitting_pairs():
    history = [
        HistoryMessage(role="user", content="q1"),
        HistoryMessage(role="assistant", content="a1"),
        HistoryMessage(role="user", content="q2"),
        HistoryMessage(role="assistant", content="a2"),
        HistoryMessage(role="user", content="q3"),
        HistoryMessage(role="assistant", content="a3"),
    ]
    recent = recent_complete_history(history, max_messages=4)
    assert [item.content for item in recent] == ["q2", "a2", "q3", "a3"]
    assert [item.role for item in recent] == ["user", "assistant", "user", "assistant"]
    assert recent_complete_history(history, max_messages=0) == []
    assert recent_complete_history(history, max_messages=1) == []


def test_synthesis_history_keeps_only_complete_recent_turns():
    history = [
        HistoryMessage(role="assistant", content="孤立助手"),
        HistoryMessage(role="user", content="q1"),
        HistoryMessage(role="assistant", content="a1"),
        HistoryMessage(role="user", content="q2"),
        HistoryMessage(role="assistant", content="a2"),
    ]
    request = ExpertRequest.model_validate({"userMessage": "接着上一轮"})
    messages = build_synthesis_messages(
        request, [], [], history, max_history=2,
    )
    contents = [message.content for message in messages[1:-1]]
    assert contents == ["q2", "a2"]
