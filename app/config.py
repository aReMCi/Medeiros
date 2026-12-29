from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

DEVELOPMENT_KEY = "unsafe-development-secret-change-me"


class Settings(BaseSettings):
    app_name: str = "Medeiros Servicios Digitales"
    environment: str = "development"
    secret_key: str = Field(default=DEVELOPMENT_KEY, repr=False)
    cookie_secure: bool = False
    database_url: str = Field(default="sqlite:///./local.db", repr=False)
    railway_project_id: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    @field_validator("database_url")
    @classmethod
    def mysql_driver(cls, value: str) -> str:
        # Railway's MYSQL_URL uses mysql://. SQLAlchemy would otherwise load MySQLdb.
        if value.startswith("mysql://"):
            return value.replace("mysql://", "mysql+pymysql://", 1)
        return value

    @model_validator(mode="after")
    def protect_deployment(self):
        if self.railway_project_id:
            self.environment = "production"
        if self.environment == "production":
            self.cookie_secure = True
            if (len(self.secret_key.strip()) < 32 or self.secret_key == DEVELOPMENT_KEY
                    or self.secret_key.startswith("replace-with-")):
                raise ValueError("Configura una SECRET_KEY aleatoria de al menos 32 caracteres.")
        if self.railway_project_id:
            try:
                url = make_url(self.database_url)
            except (ArgumentError, ValueError):
                raise ValueError("Comprueba la referencia DATABASE_URL al servicio MySQL.") from None
            if url.drivername != "mysql+pymysql" or not url.host or not url.database:
                raise ValueError("En Railway configura DATABASE_URL con la variable MYSQL_URL del servicio MySQL.")
        return self


settings = Settings()
