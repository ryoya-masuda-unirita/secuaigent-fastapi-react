import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_cors_settings
from app.core.database import get_session_maker
from app.core.errors import register_exception_handlers
from app.core.tika_client import TikaClient
from app.services.user_import_listener import start_listener_task
from app.routers import (
    assistant_categories,
    assistants,
    auth,
    credit_usage,
    feedback,
    feedback_learning_files,
    files,
    groups,
    health,
    indexes,
    libraries,
    library_tags,
    llm,
    messages,
    prompt_templates,
    rooms,
    shares,
    tenant_endpoints,
    tenants,
    token_usage,
    user_imports,
)
from app.routers.users import admin_router, user_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    """アプリ起動時にユーザーインポートのSQSリスナーをバックグラウンドタスクとして起動する。

    移植元（Spring Boot）の`@SqsListener`が同一プロセス内で常駐ポーリングするのに
    合わせ、FastAPIアプリと同一プロセス内のasyncioタスクとしてリスナーを起動する。
    `AWS_SQS_LISTENER_ENABLED=false`の場合はタスクを起動しない。
    """
    listener_task = start_listener_task(get_session_maker())
    yield
    try:
        if listener_task is not None:
            listener_task.cancel()
            try:
                await listener_task
            except asyncio.CancelledError:
                pass
    finally:
        await TikaClient.shutdown()


app = FastAPI(title="SecuAiGent server (FastAPI)", version="0.1.0", lifespan=lifespan)
register_exception_handlers(app)

cors_settings = get_cors_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_settings.cors_allowed_origins,
    allow_origin_regex=cors_settings.cors_allowed_origin_regex,
    # Cookie等の資格情報を伴うリクエスト（frontend（React）は
    # credentials: 'include' / withCredentials: true を使用）を許可するため True にする。
    allow_credentials=True,
    # 移植元（Spring Boot）の CorsConfiguration も addAllowedMethod("*") /
    # addAllowedHeader("*") で全許可しており、新しいルーターやカスタムヘッダー
    # （例: X-Tenant-ID）が増えるたびに個別追加が必要にならないよう合わせる。
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(auth.api_router)
app.include_router(admin_router)
app.include_router(user_router)
app.include_router(user_imports.admin_router)
app.include_router(groups.group_router)
app.include_router(groups.admin_group_router)
app.include_router(groups.admin_all_groups_router)
app.include_router(assistants.router)
app.include_router(assistants.admin_router)
app.include_router(rooms.router)
app.include_router(rooms.admin_router)
app.include_router(messages.router)
app.include_router(shares.router)
app.include_router(prompt_templates.prompt_template_router)
app.include_router(prompt_templates.admin_prompt_template_router)
app.include_router(tenant_endpoints.router)
app.include_router(tenant_endpoints.local_endpoint_router)
app.include_router(tenants.router)
app.include_router(indexes.admin_router)
app.include_router(files.admin_router)
app.include_router(assistant_categories.router)
app.include_router(library_tags.library_tag_router)
app.include_router(library_tags.admin_library_tag_router)
# library_tags（/api/libraries/tags）より後ろに登録すること。
# FastAPIはルート登録順にパスを照合するため、先に/api/libraries/{library_id}が
# 登録されると/api/libraries/tagsへのリクエストがそちらにマッチしてしまう。
app.include_router(libraries.library_router)
app.include_router(feedback.router)
app.include_router(feedback_learning_files.admin_router)
app.include_router(token_usage.admin_router)
app.include_router(credit_usage.router)
app.include_router(llm.router)
