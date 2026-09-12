"""
自定义课程统一错误类型。

Service 层抛 ``CustomCourseError``，API 层统一转换为 ``HTTPException``：
- 无 ``code``：``detail`` 为字符串（保持与既有接口一致的中文错误体）；
- 有 ``code``：``detail`` 为 ``{"code": ..., "message": ...}``，供前端区分
  例如「正在生成」（``code="generating"``）以触发轮询。
"""

from __future__ import annotations


class CustomCourseError(Exception):
    """自定义课程业务错误。"""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def not_found() -> CustomCourseError:
    """资源不存在或非属主。**统一 404**，不返回 403（避免泄漏 ID 是否存在）。"""
    return CustomCourseError("课程不存在", status_code=404)


def conflict(message: str, code: str | None = None) -> CustomCourseError:
    """状态不允许（已确认再确认、锁定天取讲义、正在生成等）。"""
    return CustomCourseError(message, status_code=409, code=code)


def bad_request(message: str) -> CustomCourseError:
    """创建 / 字段校验失败。"""
    return CustomCourseError(message, status_code=422)


def llm_failed(message: str) -> CustomCourseError:
    """LLM 调用或结构化输出校验失败。"""
    return CustomCourseError(message, status_code=502)
