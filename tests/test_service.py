from connector.cloud.service import CallService, status_code
from connector.cloud.store import Store
from connector.common.protocol import CallEnded, CallStarted


class FakeBitrix:
    def __init__(self):
        self.calls = []

    async def call(self, member_id, method, params=None):
        self.calls.append((method, params))
        return {"result": {"CALL_ID": "externalCall.abc"}}


def ended(**kw):
    base = dict(call_ref="1.1", ended_at=2, duration=10, billsec=0, answered=False, cause=None)
    return CallEnded(**{**base, **kw})


def test_status_code_mapping():
    assert status_code(ended(answered=True, billsec=5)) == "200"
    assert status_code(ended(cause=17)) == "486"
    assert status_code(ended(cause=21)) == "603"
    assert status_code(ended()) == "304"


async def test_call_is_registered_then_finished(tmp_path):
    store, bx = Store(str(tmp_path / "t.db")), FakeBitrix()
    store.set_extension("m1", "201", 7)
    svc = CallService(bx, store, "PBX")

    await svc.handle(
        "m1",
        CallStarted(
            call_ref="1.1",
            direction="inbound",
            extension="201",
            number="998901234567",
            started_at=1,
        ),
    )
    await svc.handle("m1", ended(answered=True, billsec=8))

    (m1, p1), (m2, p2) = bx.calls
    assert m1 == "telephony.externalcall.register" and p1["USER_ID"] == 7 and p1["TYPE"] == 2
    assert m2 == "telephony.externalcall.finish"
    assert p2["CALL_ID"] == "externalCall.abc" and p2["DURATION"] == 8
    assert p2["STATUS_CODE"] == "200"


async def test_unmapped_extension_is_skipped(tmp_path):
    store, bx = Store(str(tmp_path / "t.db")), FakeBitrix()
    svc = CallService(bx, store, "PBX")
    await svc.handle(
        "m1",
        CallStarted(
            call_ref="1.1", direction="outbound", extension="999", number="1", started_at=1
        ),
    )
    assert bx.calls == []
