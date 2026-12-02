from fastapi import APIRouter

from . import datasets_api, export_api, process_api, projects_api, suite_api, validation_api

router = APIRouter()
for m in (projects_api, datasets_api, process_api, export_api, validation_api, suite_api):
    router.include_router(m.router)
