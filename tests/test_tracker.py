from connector.agent.tracker import CallTracker
from connector.common.protocol import CallAnswered, CallEnded, CallRinging, CallStarted


def dial_begin(**kw):
    return {"Event": "DialBegin", "Linkedid": "100.1", "Uniqueid": "100.1", **kw}


def test_inbound_call_lifecycle():
    t = CallTracker()
    started = t.handle(dial_begin(CallerIDNum="998901234567", DestCallerIDNum="201"), now=10)
    assert started == [
        CallStarted(
            call_ref="100.1",
            direction="inbound",
            extension="201",
            number="998901234567",
            started_at=10,
        )
    ]

    ringing = t.handle(dial_begin(CallerIDNum="998901234567", DestCallerIDNum="202"), now=11)
    assert ringing == [CallRinging(call_ref="100.1", extension="202")]
    assert t.handle(dial_begin(CallerIDNum="998901234567", DestCallerIDNum="202"), now=11) == []

    answered = t.handle(
        {"Event": "DialEnd", "Linkedid": "100.1", "DialStatus": "ANSWER", "DestCallerIDNum": "202"},
        now=15,
    )
    assert answered == [CallAnswered(call_ref="100.1", extension="202", answered_at=15)]

    ended = t.handle(
        {"Event": "Hangup", "Linkedid": "100.1", "Uniqueid": "100.1", "Cause": "16"}, now=45
    )
    assert ended == [
        CallEnded(call_ref="100.1", ended_at=45, duration=35, billsec=30, answered=True, cause=16)
    ]


def test_outbound_number_comes_from_dialstring():
    t = CallTracker()
    msgs = t.handle(
        dial_begin(CallerIDNum="201", DestCallerIDNum="", DialString="PJSIP/trunk/998901234567"),
        now=1,
    )
    assert msgs[0].direction == "outbound"
    assert msgs[0].number == "998901234567"
    assert msgs[0].extension == "201"


def test_missed_call_has_zero_billsec():
    t = CallTracker()
    t.handle(dial_begin(CallerIDNum="998901234567", DestCallerIDNum="201"), now=0)
    ended = t.handle(
        {"Event": "Hangup", "Linkedid": "100.1", "Uniqueid": "100.1", "Cause": "19"}, now=20
    )[0]
    assert not ended.answered and ended.billsec == 0 and ended.cause == 19


def test_internal_calls_and_foreign_hangups_are_ignored():
    t = CallTracker()
    assert t.handle(dial_begin(CallerIDNum="201", DestCallerIDNum="202")) == []
    t.handle(dial_begin(CallerIDNum="998901234567", DestCallerIDNum="201"), now=0)
    # a non-first leg hanging up must not end the call
    assert t.handle({"Event": "Hangup", "Linkedid": "100.1", "Uniqueid": "100.2"}) == []
