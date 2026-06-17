import os

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.staticfiles import StaticFiles


def setup_offline_swagger(app: FastAPI, root_dir: str) -> None:
    mount = "/static/swagger-ui"
    swagger_dir = os.path.join(root_dir, "static", "swagger-ui")
    js = f"{mount}/swagger-ui-bundle.js"
    css = f"{mount}/swagger-ui.css"
    app.mount(mount, StaticFiles(directory=swagger_dir), name="swagger_ui")

    @app.get("/docs", include_in_schema=False)
    async def swagger_ui_html():
        return get_swagger_ui_html(
            openapi_url=app.openapi_url,
            title=f"{app.title} - Swagger UI",
            swagger_js_url=js,
            swagger_css_url=css,
        )
