"""Idempotent application seed: aircraft, components, engineers, cost params, regulatory corpus + embeddings."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from ..db.models import (Aircraft, Component, DocChunk, EngineerRow, FleetCostParam, RegDocument)
from ..rag.corpus import Corpus
from ..rag.embed import make_embedder
from ..services import fleet
from ..services.kpi import DEFAULT_PARAMS


def seed_app(engine: Engine, n_aircraft: int = 4, today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    counts = {"aircraft": 0, "components": 0, "engineers": 0, "params": 0, "documents": 0, "chunks": 0}
    corpus = Corpus.load()
    emb = make_embedder().fit([c.text for c in corpus.chunks])
    vecs = emb.encode([c.text for c in corpus.chunks])
    with Session(engine) as s, s.begin():
        for ac in fleet.aircraft_ids(n_aircraft):
            if s.get(Aircraft, ac) is None:
                i = fleet.aircraft_info(ac)
                s.add(Aircraft(aircraft_id=ac, msn=i["msn"], type=i["type"], mods=i["mods"], flight_hours=0, cycles=0))
                counts["aircraft"] += 1
        s.flush()
        for c in fleet.all_components(n_aircraft):
            if s.get(Component, c.component_id) is None:
                s.add(Component(component_id=c.component_id, aircraft_id=c.aircraft_id, component_type=c.component_type,
                                part_number=c.part_number, ata=c.ata, cycles_base=c.cycles_base,
                                description=fleet.DISPLAY[c.component_type]))
                counts["components"] += 1
        engineers = [("ENG-001", "Dana Whitfield", "CERTIFYING_ENGINEER", (today + timedelta(days=365)).isoformat()),
                     ("ENG-002", "Rohan Mehta", "CERTIFYING_ENGINEER", "2025-01-31"),  # licence EXPIRED (demo refusal)
                     ("REV-001", "Sofia Lindqvist", "REVIEWER", (today + timedelta(days=365)).isoformat())]
        for eid, name, role, lic in engineers:
            if s.get(EngineerRow, eid) is None:  # never overwrite an enrolled key
                s.add(EngineerRow(engineer_id=eid, name=name, role=role, license_expires=lic, public_key="", key_revoked=False))
                counts["engineers"] += 1
        for k, (v, unit, desc) in DEFAULT_PARAMS.items():
            if s.get(FleetCostParam, k) is None:
                s.add(FleetCostParam(name=k, value=v, unit=unit, description=desc))
                counts["params"] += 1
        for d in corpus.docs.values():
            if s.get(RegDocument, d.key) is None:
                s.add(RegDocument(doc_key=d.key, doc_id=d.doc_id, revision=d.revision, title=d.title, kind=d.kind,
                                  superseded_by=d.superseded_by, effectivity=d.effectivity))
                counts["documents"] += 1
        s.flush()
        for c, v in zip(corpus.chunks, vecs):
            if s.get(DocChunk, c.chunk_id) is None:
                s.add(DocChunk(chunk_id=c.chunk_id, doc_key=c.doc_key, text=c.text, embedding=[round(float(x), 5) for x in v]))
                counts["chunks"] += 1
    return counts
