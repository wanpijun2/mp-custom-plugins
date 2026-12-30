"""插件动态 API 的公共响应模型。"""

from typing import Any, Dict

from pydantic import BaseModel, Field


class PluginApiResponse(BaseModel):
    """MoviePilot V3 插件动态 API 统一响应信封模型。"""

    success: bool = True
    message: str = ""
    data: Dict[str, Any] = Field(default_factory=dict)
