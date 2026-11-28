"""Connection settings for the Supabase adapter."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class CoreConfig:
    supabase_url: str
    anon_key: str
    service_role_key: str | None = None

    @classmethod
    def from_env(cls) -> "CoreConfig":
        """Reads SUPABASE_URL, SUPABASE_ANON_KEY and (optional) SUPABASE_SERVICE_ROLE_KEY."""
        try:
            return cls(
                supabase_url=os.environ["SUPABASE_URL"],
                anon_key=os.environ["SUPABASE_ANON_KEY"],
                service_role_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or None,
            )
        except KeyError as e:
            raise RuntimeError(f"Missing environment variable {e.args[0]}") from None
