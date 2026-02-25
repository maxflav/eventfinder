"""SQLAlchemy database models and session management."""

from datetime import datetime
from typing import Optional
from sqlalchemy import (
    create_engine,
    Column,
    String,
    Integer,
    Float,
    Boolean,
    DateTime,
    Text,
    Index,
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.engine import Engine

from config import Config

Base = declarative_base()


class Event(Base):
    """Event model matching the event schema."""

    __tablename__ = "events"

    id = Column(String(255), primary_key=True)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=True)
    venue_name = Column(String(255), nullable=True)
    address = Column(String(500), nullable=True)
    lat = Column(Float, nullable=True)
    lon = Column(Float, nullable=True)
    city = Column(String(100), nullable=True)
    price = Column(Float, nullable=True)
    currency = Column(String(10), nullable=True, default="USD")
    age_suitability = Column(String(100), nullable=True)
    ticket_required = Column(Boolean, default=False)
    ticket_url = Column(String(1000), nullable=True)
    source = Column(String(100), nullable=False)
    source_url = Column(String(1000), nullable=True)
    tags = Column(Text, nullable=True)  # JSON array stored as text
    relevance = Column(Integer, default=0)  # 0-100 score
    urgent_ticket = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Dedup hash for matching
    dedup_hash = Column(String(64), nullable=True, index=True)

    __table_args__ = (
        Index("idx_start_time_city", "start_time", "city"),
        Index("idx_relevance", "relevance"),
        Index("idx_urgent", "urgent_ticket"),
    )

    def to_dict(self) -> dict:
        """Convert event to dictionary."""
        import json
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "venue_name": self.venue_name,
            "address": self.address,
            "lat": self.lat,
            "lon": self.lon,
            "city": self.city,
            "price": self.price,
            "currency": self.currency,
            "age_suitability": self.age_suitability,
            "ticket_required": self.ticket_required,
            "ticket_url": self.ticket_url,
            "source": self.source,
            "source_url": self.source_url,
            "tags": json.loads(self.tags) if self.tags else [],
            "relevance": self.relevance,
            "urgent_ticket": self.urgent_ticket,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Source(Base):
    """Track data sources and their last fetch time."""

    __tablename__ = "sources"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, unique=True)
    url = Column(String(1000), nullable=True)
    source_type = Column(String(50), nullable=False)  # api, scrape, search
    last_fetched = Column(DateTime, nullable=True)
    last_success = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)
    events_found = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class NotificationSent(Base):
    """Track sent notifications to avoid duplicates."""

    __tablename__ = "notifications_sent"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(255), nullable=False, index=True)
    notification_type = Column(String(50), nullable=False)  # alert, digest
    sent_at = Column(DateTime, default=datetime.utcnow)
    telegram_message_id = Column(String(100), nullable=True)

    __table_args__ = (
        Index("idx_event_type", "event_id", "notification_type"),
    )


# Engine and session management
_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None


def get_engine() -> Engine:
    """Get or create the database engine."""
    global _engine
    if _engine is None:
        _engine = create_engine(
            Config.get_database_url(),
            echo=False,
            connect_args={"check_same_thread": False}  # SQLite specific
        )
    return _engine


def get_session() -> Session:
    """Get a new database session."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine())
    return _SessionLocal()


def init_db() -> None:
    """Initialize the database, creating all tables."""
    engine = get_engine()
    Base.metadata.create_all(engine)
    print("Database initialized successfully.")
