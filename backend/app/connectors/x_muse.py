from app.connectors.base import BaseConnector, ConnectorResult
from app.models import Source


class XMuseConnector(BaseConnector):
    """The Muse X source accepts imports exclusively. Never request X or mark it failed."""
    mode="muse"

    async def collect(self,source: Source) -> ConnectorResult:
        return ConnectorResult([],self.mode,"waiting_ingest")
