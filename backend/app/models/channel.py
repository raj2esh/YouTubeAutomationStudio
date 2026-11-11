from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base, UTCDateTime, new_id, utcnow


class ChannelConnection(Base):
    __tablename__ = "channel_connections"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    channel_id: Mapped[str] = mapped_column(String(64))
    channel_title: Mapped[str] = mapped_column(String(256))
    channel_thumbnail: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_email_if_available: Mapped[str | None] = mapped_column(String(256), nullable=True)
    encrypted_token_reference: Mapped[str] = mapped_column(String(128))        # name of the encrypted settings row holding the token
    scopes: Mapped[str | None] = mapped_column(Text, nullable=True)
    connection_status: Mapped[str] = mapped_column(String(24), default="CONNECTED")   # CONNECTED | EXPIRED | REVOKED | DISCONNECTED
    connected_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
