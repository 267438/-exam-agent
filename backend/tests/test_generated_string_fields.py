"""Generated VARCHAR boundaries: reject before persistence; manual profile stays 422."""

import asyncio
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["APP_ENV"] = "development"
os.environ["AUTH_SECRET_KEY"] = "generated-string-test-secret"
os.environ["LLM_API_KEY"] = "not-called"

from fastapi import HTTPException
from app.services.profile_service import profile_service
from app.services.review_service import review_service
from app.services.plan_service import plan_service


class GeneratedStringTests(unittest.TestCase):
    def test_profile_rejects_overlong_and_wrong_types_before_save(self):
        limits = {"target_exam": 50, "target_region": 100, "current_stage": 20, "study_rhythm": 200, "exam_date": 10}
        with mock.patch("app.services.profile_service.ProfileRepository") as repo:
            for field, maximum in limits.items():
                for value in ["长" * (maximum + 1), 7, True, [], {}]:
                    with self.subTest(field=field, value_type=type(value).__name__):
                        with self.assertRaises(ValueError):
                            profile_service.save_profile(None, "owner", {field: value})
            repo.assert_not_called()

    def test_manual_profile_preserves_normal_updates_without_truncating(self):
        with mock.patch("app.services.profile_service.ProfileRepository") as repo:
            values = {"target_exam": "国考", "target_region": "河南", "current_stage": "基础学习", "study_rhythm": "早晨一小时", "exam_date": None, "ignored": "ignored"}
            profile_service.save_profile(None, "owner", values)
            repo.return_value.save.assert_called_once_with("owner", {key: value for key, value in values.items() if key not in {"exam_date", "ignored"}})

    def test_review_rejects_string_boundaries_and_shapes_before_create(self):
        limits = {"module": 50, "error_reason": 50, "knowledge_point": 200, "next_review_date": 10}
        with mock.patch("app.services.review_service.call_llm_for_plan_review") as llm, mock.patch("app.services.review_service.WrongQuestionRepository") as repo:
            for field, maximum in limits.items():
                for value in ["长" * (maximum + 1), 7, [], {}]:
                    llm.return_value = {"wrong_question_review": {"items": [{field: value}]}}
                    with self.subTest(field=field, value_type=type(value).__name__):
                        with self.assertRaises(ValueError):
                            review_service.analyze(None, "owner", "题目", user_profile={})
            for result in [[], {"wrong_question_review": []}, {"wrong_question_review": {"items": {}}}, {"wrong_question_review": {"items": [7]}}]:
                llm.return_value = result
                with self.assertRaises(ValueError):
                    review_service.analyze(None, "owner", "题目", user_profile={})
            repo.assert_not_called()

    def test_generated_profile_is_rejected_before_plan_persistence(self):
        with mock.patch.object(profile_service, "get_profile_dict", return_value={}), mock.patch("app.services.plan_service.call_llm_for_plan_review", return_value={"profile_update": {"current_stage": "长" * 21}, "study_plan": {"plan_goal": "goal"}}), mock.patch("app.services.plan_service.StudyPlanRepository") as repo:
            with self.assertRaises(ValueError):
                plan_service.generate_plan(None, "owner", "计划")
            repo.assert_not_called()

    def test_api_maps_generated_failures_to_502_and_manual_profile_to_422(self):
        from app.api import plan, profile, review
        from app.schemas.plan_schema import PlanGenerateRequest
        from app.schemas.profile_schema import ProfileUpdate
        from app.schemas.review_schema import ReviewAnalyzeRequest
        from app.services.string_field_validation import StringFieldValidationError
        error = StringFieldValidationError("字段超过数据库上限")
        user = SimpleNamespace(id="owner")
        with mock.patch.object(profile_service, "save_profile", side_effect=error):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(profile.update_profile(ProfileUpdate(target_exam="国考"), user, None))
            self.assertEqual(raised.exception.status_code, 422)
        with mock.patch.object(plan_service, "generate_plan", side_effect=error):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(plan.generate_plan(PlanGenerateRequest(user_request="计划"), user, None))
            self.assertEqual(raised.exception.status_code, 502)
        with mock.patch.object(review_service, "analyze", side_effect=error):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(review.analyze_question(ReviewAnalyzeRequest(question="题目"), user, None))
            self.assertEqual(raised.exception.status_code, 502)


if __name__ == "__main__":
    unittest.main(verbosity=2)
