"""Composition root: wires stores, agents, ERP, ticket service and orchestrator."""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from sqlalchemy import Engine

from ..config import Settings
from ..core.audit import AuditLog
from ..core.llm import LLM, get_llm
from ..db.seed import seed_app
from ..db.session import init_db, make_engine
from ..erp.logistics_agent import LogisticsAgent
from ..erp.mock_erp import ErpBackend, MockErp
from ..erp.seed import seed_erp
from ..graph.orchestrator import Deps, Orchestrator
from ..graph.ports import Notify, no_notify
from ..rag.agent import ComplianceAgent
from ..rag.corpus import Corpus
from ..rag.retriever import HybridRetriever
from ..twin.ensemble import TwinModel
from ..twin.train import ensure_weights
from .erp_write import ErpWriteCredential, SqliteErpWriter
from .stores import Stores
from .ticket_service import TicketService


@dataclass
class System:
    settings: Settings
    engine: Engine
    erp_engine: Engine
    audit: AuditLog
    stores: Stores
    erp_backend: ErpBackend
    erp: MockErp
    twin: TwinModel
    llm: LLM
    retriever: HybridRetriever
    orchestrator: Orchestrator
    ticket_service: TicketService
    clock: Callable[[], float]

    def close(self) -> None:
        self.orchestrator.close()
        self.engine.dispose()
        self.erp_engine.dispose()


def _ensure_dir(url: str) -> None:
    if url.startswith("sqlite:///"):
        p = Path(url[len("sqlite:///"):])
        if str(p) not in (":memory:", ""):
            p.parent.mkdir(parents=True, exist_ok=True)


def build_system(settings: Settings, *, clock: Callable[[], float] = time.time, llm: Optional[LLM] = None,
                 twin: Optional[TwinModel] = None, notify: Notify = no_notify) -> System:
    _ensure_dir(settings.database_url)
    _ensure_dir(settings.erp_database_url)
    engine = make_engine(settings.database_url)
    erp_engine = engine if settings.erp_database_url == settings.database_url else make_engine(settings.erp_database_url)
    init_db(engine, erp_engine)
    seed_app(engine, settings.sim_aircraft)
    seed_erp(erp_engine)

    token = settings.erp_write_token or secrets.token_urlsafe(32)
    backend = ErpBackend(erp_engine, clock, write_token=token)
    erp = MockErp(backend)
    audit = AuditLog(engine)
    stores = Stores(engine)
    llm = llm or get_llm(settings.anthropic_api_key)
    twin = twin or ensure_weights(Path(settings.weights_dir))
    twin.refine_steps = settings.refine_steps
    retriever = HybridRetriever(Corpus.load())
    compliance = ComplianceAgent(retriever, llm)
    logistics = LogisticsAgent(erp, llm, clock, ttl_s=settings.hold_ttl_s)
    ticket_service = TicketService(SqliteErpWriter(backend), ErpWriteCredential(token), stores.get_engineer, audit)
    deps = Deps(audit=audit, stores=stores, twin=twin, compliance=compliance, logistics=logistics,
                release_holds=erp.release_all, ticket_port=ticket_service, clock=clock, notify=notify,
                max_revisions=settings.max_revisions, refine=settings.refine_steps > 0, hold_ttl_s=settings.hold_ttl_s)
    orch = Orchestrator(deps, settings.checkpoint_path)
    return System(settings, engine, erp_engine, audit, stores, backend, erp, twin, llm, retriever, orch, ticket_service, clock)
