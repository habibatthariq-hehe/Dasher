from abc import ABC, abstractmethod

class Validator(BaseModel):
    pass

class ValidatorInput(BaseModel):
    candidate: dict
