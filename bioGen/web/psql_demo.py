import os
import sqlalchemy as sa
from sqlalchemy import create_engine, Column, Text, ForeignKey, Boolean, Integer, ARRAY
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import sessionmaker

# Declare the ORM base.
Base = declarative_base()


#### SEE https://docs.chainlit.io/data-layers/sqlalchemy
### INITIAL SCHEMA FOR CHAINLIT
# Users
class User(Base):
    __tablename__ = "users"
    id = Column(UUID(as_uuid=True), primary_key=True)
    identifier = Column(Text, nullable=False, unique=True)
    metadata_ = Column('metadata', JSONB, nullable=False)
    createdAt = Column(Text)

# Threads
class Thread(Base):
    __tablename__ = "threads"
    id = Column(UUID(as_uuid=True), primary_key=True)
    createdAt = Column(Text)
    name = Column(Text)
    userId = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    userIdentifier = Column(Text)
    tags = Column(ARRAY(Text))
    metadata_ = Column('metadata', JSONB)

# Steps
class Step(Base):
    __tablename__ = "steps"
    id = Column(UUID(as_uuid=True), primary_key=True)
    name = Column(Text, nullable=False)
    type = Column(Text, nullable=False)
    threadId = Column(UUID(as_uuid=True), ForeignKey("threads.id", ondelete="CASCADE"), nullable=False)
    parentId = Column(UUID(as_uuid=True))
    streaming = Column(Boolean, nullable=False)
    waitForAnswer = Column(Boolean)
    isError = Column(Boolean)
    metadata_ = Column('metadata', JSONB)
    tags = Column(ARRAY(Text))
    input = Column(Text)
    output = Column(Text)
    createdAt = Column(Text)
    command = Column(Text)
    start = Column(Text)
    end = Column(Text)
    generation = Column(JSONB)
    showInput = Column(Text)
    language = Column(Text)
    indent = Column(Integer)
    defaultOpen = Column(Boolean)  # Open by default.
    disableFeedback = Column(Boolean)  # Nullable feedback setting.

# Elements
class Element(Base):
    __tablename__ = "elements"
    id = Column(UUID(as_uuid=True), primary_key=True)
    threadId = Column(UUID(as_uuid=True), ForeignKey("threads.id", ondelete="CASCADE"))
    type = Column(Text)
    url = Column(Text)
    chainlitKey = Column(Text)
    name = Column(Text, nullable=False)
    display = Column(Text)
    objectKey = Column(Text)
    size = Column(Text)
    page = Column(Integer)
    language = Column(Text)
    forId = Column(UUID(as_uuid=True))
    mime = Column(Text)
    props = Column(JSONB)

# Feedback
class Feedback(Base):
    __tablename__ = "feedbacks"
    id = Column(UUID(as_uuid=True), primary_key=True)
    forId = Column(UUID(as_uuid=True), nullable=False)
    threadId = Column(UUID(as_uuid=True), ForeignKey("threads.id", ondelete="CASCADE"), nullable=False)
    value = Column(Integer, nullable=False)
    comment = Column(Text)

# Initialize the database.
if __name__ == "__main__":
    # Use your own database URL.
    DATABASE_URL = "postgresql://postgres:biogendata@127.0.0.1:5432/chainlit_db"
    # DATABASE_URL = os.getenv("DATABASE_URL")  # Read the URL from the environment.

    engine = create_engine(DATABASE_URL, echo=True)  # Log SQL statements.

    # Warning: dropping tables destroys existing data.
    #print("Dropping existing tables...")
    Base.metadata.drop_all(engine)  # Drop tables in dependency order.
    #print("Existing tables dropped!")

    # Create all tables.
    Base.metadata.create_all(engine)

    # Inspect the tables.
    Session = sessionmaker(bind=engine)
    session = Session()
    print("Database initialized successfully! Tables created:")
    print([table.name for table in Base.metadata.tables.values()])
    session.close()