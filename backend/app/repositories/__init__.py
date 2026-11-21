from sqlalchemy.orm import Session as ORMSession


class Repository:
    def __init__(self, model):
        self.model = model

    def add(self, db: ORMSession, instance):
        db.add(instance)
        db.commit()
        db.refresh(instance)
        return instance

    def get(self, db: ORMSession, identifier):
        return db.query(self.model).filter(self.model.id == identifier).first()

    def list(self, db: ORMSession, limit: int = 100, offset: int = 0):
        return db.query(self.model).limit(limit).offset(offset).all()

    def delete(self, db: ORMSession, instance):
        db.delete(instance)
        db.commit()
