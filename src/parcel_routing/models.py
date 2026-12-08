"""Load the complete migration model registry and retain the ORM import surface."""

from parcel_routing.core.database import Base as Base
from parcel_routing.modules.auth.models import CabinetAccessToken as CabinetAccessToken
from parcel_routing.modules.auth.models import Shop as Shop
from parcel_routing.modules.auth.models import ShopMember as ShopMember
from parcel_routing.modules.auth.models import StaffAccount as StaffAccount
from parcel_routing.modules.catalog.models import Carrier as Carrier
from parcel_routing.modules.catalog.models import PickupPoint as PickupPoint
from parcel_routing.modules.orders.models import Batch as Batch
from parcel_routing.modules.orders.models import OrderItem as OrderItem
from parcel_routing.modules.orders.models import Parcel as Parcel
from parcel_routing.modules.orders.models import ShopOrder as ShopOrder
from parcel_routing.modules.orders.plans.models import OrderDecision as OrderDecision
from parcel_routing.modules.orders.plans.models import PlanVersion as PlanVersion
from parcel_routing.modules.orders.plans.models import RouteLock as RouteLock
from parcel_routing.modules.orders.shipments.models import (
    ShipmentRegistration as ShipmentRegistration,
)
from parcel_routing.modules.partner_applications.models import (
    PartnerApplication as PartnerApplication,
)
