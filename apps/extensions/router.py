from fastapi import APIRouter

from . import (
    assets,
    automation,
    capability_catalog,
    demo_packs,
    documents,
    growth,
    sharing,
)

capability_catalog.assemble()
router = APIRouter()
router.include_router(assets.router)
router.include_router(sharing.router)
router.include_router(growth.router)
router.include_router(automation.router)
router.include_router(documents.router)
router.include_router(demo_packs.router)
