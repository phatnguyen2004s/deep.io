from pydantic import BaseModel, ConfigDict


class SchemaModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=False)

    def toJsonDict(self) -> dict:
        return self.model_dump(mode="json", exclude_none=True)
