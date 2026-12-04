from parcel_routing.core.config import settings
from parcel_routing.core.database import DatabaseHelper as DatabaseHelper

db_helper = DatabaseHelper(url=settings.db.url, echo=settings.db.echo)
