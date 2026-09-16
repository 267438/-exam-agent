"""
小测通过后的「下一课后台预生成」（CHG-030）。

动机：按需生成一次 LLM 调用要数十秒，用户点「进入下一天」才触发就得干等。
小测通过是明确的 POST 用户动作（非 GET 浏览），此刻把下一天的内容在后台
提前生成，用户确认弹框、看完成绩单再进入下一天时，内容通常已经生成完毕。

纪律（与 AGENTS.md 第 15/16 条配套）：

- **GET 接口仍然只读**，预生成只挂在「小测提交判分」这个 POST 之后；
- 预生成复用既有的生成入口与状态机（``generate_day_content`` /
  ``get_or_create_lesson``），门控、占位、超时接管全部沿用——
  这里**不新开任何生成路径**，只是换了个调用时机与线程；
- 每个后台任务使用**独立的数据库会话**（请求会话随响应关闭，
  且 FastAPI 的 sync BackgroundTask 在 threadpool 中执行，不可跨线程
  共用 Session）；
- 预生成是体验优化而非功能前置：任何失败只记日志、**绝不抛出**，
  用户仍可在生成面板手动触发重试。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def pregen_next_day(user_id: str, day: int, total_days: int) -> None:
    """
    后台预生成大模型学习的 Day N+1 内容（私有 + 待审，仍需人工确认生效）。

    复用 ``generate_day_content`` 的全部既有门控：只有「当前待学的那一天」
    才真正调用 LLM；平台课已覆盖、已在生成、已生成待审、回刷旧 Day 等
    情况都是**零花费**的早退，因此调用方无需自己先判断。

    Args:
        user_id: 刚通过小测的用户。
        day: 要预生成的天数（通常是刚通过的天 + 1）。
        total_days: 路线总天数（防越界）。
    """
    # 延迟导入：避免 services 包级别的循环依赖，且让单测可以只打桩本函数
    from app.core.database import SessionLocal
    from app.services.ai_learning_service import ai_learning_service

    if day < 1 or day > total_days:
        return
    db = SessionLocal()
    try:
        result = ai_learning_service.generate_day_content(db, user_id, day)
        logger.info("预生成 Day %s（user=%s）结果: %s", day, user_id, result.get("status"))
    except Exception:  # noqa: BLE001
        # 预生成是体验优化，失败绝不能影响已返回的判分结果；
        # 用户仍可在生成面板手动重试。
        logger.exception("预生成 Day %s（user=%s）失败", day, user_id)
    finally:
        db.close()


def pregen_next_lesson(user_id: str, course_id: int, day: int) -> None:
    """
    后台预生成自定义课程的 Day N+1 讲义（2/3 通过后触发）。

    复用 ``get_or_create_lesson`` 的既有门控与状态机：锁定期 / 越界天 404、
    讲义已 ready 直接返回、生成中不重复触发——零花费早退同样由被调方保证。

    Args:
        user_id: 刚通过小测的用户。
        course_id: 课程 ID。
        day: 要预生成的天数（通常是刚通过的天 + 1）。
    """
    from app.core.database import SessionLocal
    from app.services.custom_course_errors import CustomCourseError
    from app.services.custom_course_service import custom_course_service

    db = SessionLocal()
    try:
        custom_course_service.get_or_create_lesson(db, user_id, course_id, day)
        logger.info("预生成讲义 course=%s day=%s（user=%s）完成", course_id, day, user_id)
    except CustomCourseError as e:
        # 越界天 / 课程已删等业务错误是「没有下一天可预生成」的正常情况
        logger.info("预生成讲义跳过 course=%s day=%s（user=%s）: %s", course_id, day, user_id, e)
    except Exception:  # noqa: BLE001
        # 同上：失败只记日志，用户仍可在讲义面板重新拉取（GET 同步生成）
        logger.exception("预生成讲义 course=%s day=%s（user=%s）失败", course_id, day, user_id)
    finally:
        db.close()
