from typing import Literal

ADAPTER_CODE_PATTERN = r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$"
CITY_KATOTTG_PATTERN = r"^UA[0-9]{17}$"

type PointType = Literal["branch", "locker"]
