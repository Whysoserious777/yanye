from pydantic import BaseModel, ConfigDict, StrictBool


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: StrictBool = False
    remember: StrictBool = False
    confirm_risk: StrictBool = False
