"""Messages exchanged between the PBX agent and the cloud service over WebSocket.

Agent -> cloud: call.started, call.ringing, call.answered, call.ended, recording.ready
Cloud -> agent: originate
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

Direction = Literal["inbound", "outbound"]


class CallStarted(BaseModel):
    type: Literal["call.started"] = "call.started"
    call_ref: str  # Asterisk Linkedid, identifies the whole call
    direction: Direction
    extension: str  # internal extension involved
    number: str  # external party number
    started_at: float  # unix timestamp


class CallRinging(BaseModel):
    """Another internal extension started ringing for an already known call (ring groups)."""

    type: Literal["call.ringing"] = "call.ringing"
    call_ref: str
    extension: str


class CallAnswered(BaseModel):
    type: Literal["call.answered"] = "call.answered"
    call_ref: str
    extension: str
    answered_at: float


class CallEnded(BaseModel):
    type: Literal["call.ended"] = "call.ended"
    call_ref: str
    ended_at: float
    duration: int  # total seconds
    billsec: int  # seconds since answer, 0 if not answered
    answered: bool
    cause: int | None = None  # Q.931 hangup cause


class RecordingReady(BaseModel):
    type: Literal["recording.ready"] = "recording.ready"
    call_ref: str
    filename: str
    content_b64: str


class Originate(BaseModel):
    type: Literal["originate"] = "originate"
    extension: str
    number: str


AgentMessage = Annotated[
    CallStarted | CallRinging | CallAnswered | CallEnded | RecordingReady,
    Field(discriminator="type"),
]
agent_message_adapter: TypeAdapter[AgentMessage] = TypeAdapter(AgentMessage)
