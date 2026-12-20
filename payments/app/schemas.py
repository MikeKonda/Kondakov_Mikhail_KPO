from pydantic import BaseModel, ConfigDict, Field


class TopUp(BaseModel):
    amount: int = Field(gt=0)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    balance: int