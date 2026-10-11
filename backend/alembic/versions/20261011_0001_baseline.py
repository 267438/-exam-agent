"""Immutable full schema baseline, frozen 2026-10-11.

Never import application models from a revision. Subsequent changes require a new revision.
"""
from alembic import op
import sqlalchemy as sa

revision = "20261011_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Frozen full baseline.
    op.create_table('ai_learning_chunk',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('owner_user_id', sa.String(length=50), nullable=False, comment='所有者：__public__ 为平台课程，其它为用户名'),
    sa.Column('origin', sa.String(length=20), nullable=False, comment='来源：course / user'),
    sa.Column('course_slug', sa.String(length=80), nullable=False, comment='公开课 slug，默认 agent-learning'),
    sa.Column('day', sa.Integer(), nullable=False, comment='课程天数'),
    sa.Column('section_type', sa.String(length=20), nullable=False, comment='块类型'),
    sa.Column('sub_types', sa.JSON(), nullable=False, comment='子类型锚点列表'),
    sa.Column('seq', sa.Integer(), nullable=False, comment='同日内的顺序号'),
    sa.Column('title', sa.String(length=300), nullable=False, comment='标题'),
    sa.Column('content', sa.Text(), nullable=False, comment='Markdown 正文'),
    sa.Column('options', sa.JSON(), nullable=False, comment='选择题选项'),
    sa.Column('java_code', sa.Text(), nullable=False, comment='抽取出的 java 代码块'),
    sa.Column('tags', sa.JSON(), nullable=False, comment='检索标签'),
    sa.Column('is_weak', sa.Boolean(), nullable=False, comment='是否属于学习者薄弱点'),
    sa.Column('source_file', sa.String(length=120), nullable=False, comment='来源文件名'),
    sa.Column('anchor', sa.String(length=200), nullable=False, comment='稳定锚点'),
    sa.Column('embedding', sa.JSON(), nullable=True, comment='预留：向量'),
    sa.Column('char_count', sa.Integer(), nullable=False, comment='正文字符数'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_ai_learning_chunk_course_slug'), 'ai_learning_chunk', ['course_slug'], unique=False)
    op.create_index(op.f('ix_ai_learning_chunk_day'), 'ai_learning_chunk', ['day'], unique=False)
    op.create_index(op.f('ix_ai_learning_chunk_owner_user_id'), 'ai_learning_chunk', ['owner_user_id'], unique=False)
    op.create_index(op.f('ix_ai_learning_chunk_section_type'), 'ai_learning_chunk', ['section_type'], unique=False)
    op.create_index('uq_chunk_owner_slug_day_anchor', 'ai_learning_chunk', ['owner_user_id', 'course_slug', 'day', 'anchor'], unique=True, sqlite_where=sa.text("owner_user_id <> '__public__'"), postgresql_where=sa.text("owner_user_id <> '__public__'"))
    op.create_index('uq_chunk_public_slug_day_anchor', 'ai_learning_chunk', ['course_slug', 'day', 'anchor'], unique=True, sqlite_where=sa.text("owner_user_id = '__public__'"), postgresql_where=sa.text("owner_user_id = '__public__'"))
    op.create_table('ai_learning_course',
    sa.Column('slug', sa.String(length=80), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('total_days', sa.Integer(), nullable=False),
    sa.Column('allow_generated_days', sa.Boolean(), nullable=False),
    sa.Column('content_version', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='最近一次 ingest'),
    sa.PrimaryKeyConstraint('slug')
    )
    op.create_table('ai_learning_generated_day',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False, comment='归属用户'),
    sa.Column('course_slug', sa.String(length=80), nullable=False, comment='公开课 slug'),
    sa.Column('day', sa.Integer(), nullable=False, comment='课程天数'),
    sa.Column('status', sa.String(length=20), nullable=False, comment='生成与审核状态'),
    sa.Column('topic', sa.String(length=400), nullable=False, comment='学习主题'),
    sa.Column('stage', sa.String(length=100), nullable=False, comment='所属阶段'),
    sa.Column('difficulty', sa.String(length=20), nullable=False, comment='难度'),
    sa.Column('content_json', sa.JSON(), nullable=False, comment='结构化正文'),
    sa.Column('quiz', sa.JSON(), nullable=False, comment='小测（含答案与解析）'),
    sa.Column('raw_llm_output', sa.Text(), nullable=False, comment='LLM 原始输出'),
    sa.Column('error_message', sa.Text(), nullable=False, comment='失败原因'),
    sa.Column('generating_started_at', sa.DateTime(), nullable=True, comment='开始生成的时刻'),
    sa.Column('reviewed_at', sa.DateTime(), nullable=True, comment='审核时刻'),
    sa.Column('ai_review', sa.JSON(), nullable=False, comment='AI 审查结论（仅建议）'),
    sa.Column('ai_reviewed_at', sa.DateTime(), nullable=True, comment='AI 审查时刻'),
    sa.Column('ai_review_model', sa.String(length=100), nullable=False, comment='执行审查的模型名'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'course_slug', 'day', name='uq_ai_learning_generated_day_user_slug_day')
    )
    op.create_index(op.f('ix_ai_learning_generated_day_course_slug'), 'ai_learning_generated_day', ['course_slug'], unique=False)
    op.create_index(op.f('ix_ai_learning_generated_day_day'), 'ai_learning_generated_day', ['day'], unique=False)
    op.create_index(op.f('ix_ai_learning_generated_day_user_id'), 'ai_learning_generated_day', ['user_id'], unique=False)
    op.create_table('ai_learning_progress',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('course_slug', sa.String(length=80), nullable=False, comment='公开课 slug'),
    sa.Column('day', sa.Integer(), nullable=False, comment='课程天数'),
    sa.Column('study_date', sa.String(length=10), nullable=False, comment='学习日期'),
    sa.Column('topic', sa.String(length=400), nullable=False, comment='学习主题'),
    sa.Column('mastery_status', sa.String(length=50), nullable=False, comment='掌握状态'),
    sa.Column('interval_note', sa.Text(), nullable=False, comment='间隔说明'),
    sa.Column('learned_points', sa.JSON(), nullable=False, comment='已学知识点'),
    sa.Column('pending_route', sa.JSON(), nullable=False, comment='待学路线'),
    sa.Column('weak_points', sa.JSON(), nullable=False, comment='薄弱点列表'),
    sa.Column('quiz_score', sa.Float(), nullable=True, comment='小测得分'),
    sa.Column('quiz_total', sa.Integer(), nullable=True, comment='小测题数'),
    sa.Column('quiz_taken', sa.Boolean(), nullable=False, comment='小测是否已作答'),
    sa.Column('practice_evidence', sa.JSON(), nullable=True, comment='实战自评证据'),
    sa.Column('source_file', sa.String(length=120), nullable=False, comment='来源文件名'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'course_slug', 'day', name='uq_ai_learning_progress_user_slug_day')
    )
    op.create_index(op.f('ix_ai_learning_progress_course_slug'), 'ai_learning_progress', ['course_slug'], unique=False)
    op.create_index(op.f('ix_ai_learning_progress_user_id'), 'ai_learning_progress', ['user_id'], unique=False)
    op.create_table('ai_learning_seed',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('course_slug', sa.String(length=80), nullable=False),
    sa.Column('seeded_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='该课播种时刻'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'course_slug', name='uq_ai_learning_seed_user_slug')
    )
    op.create_index(op.f('ix_ai_learning_seed_course_slug'), 'ai_learning_seed', ['course_slug'], unique=False)
    op.create_index(op.f('ix_ai_learning_seed_user_id'), 'ai_learning_seed', ['user_id'], unique=False)
    op.create_table('custom_course',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('topic', sa.Text(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('level', sa.String(length=20), nullable=False),
    sa.Column('target_days', sa.Integer(), nullable=True),
    sa.Column('daily_minutes', sa.Integer(), nullable=True),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('learner_identity', sa.Text(), nullable=False),
    sa.Column('source_mode', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('outline', sa.JSON(), nullable=False),
    sa.Column('assumptions', sa.JSON(), nullable=False),
    sa.Column('follow_up_question', sa.Text(), nullable=False),
    sa.Column('raw_outline_llm', sa.Text(), nullable=False),
    sa.Column('error_message', sa.Text(), nullable=False),
    sa.Column('generating_started_at', sa.DateTime(), nullable=True),
    sa.Column('outline_ai_review', sa.JSON(), nullable=False),
    sa.Column('outline_ai_reviewed_at', sa.DateTime(), nullable=True),
    sa.Column('outline_ai_review_model', sa.String(length=100), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_custom_course_status'), 'custom_course', ['status'], unique=False)
    op.create_index('ix_custom_course_user_created', 'custom_course', ['user_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_custom_course_user_id'), 'custom_course', ['user_id'], unique=False)
    op.create_index('ix_custom_course_user_status', 'custom_course', ['user_id', 'status'], unique=False)
    op.create_table('exam_attempt',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=False),
    sa.Column('submission_id', sa.String(length=100), nullable=False),
    sa.Column('question_id', sa.String(length=80), nullable=False),
    sa.Column('question_version', sa.String(length=20), nullable=False),
    sa.Column('family_id', sa.String(length=80), nullable=False),
    sa.Column('skill_id', sa.String(length=50), nullable=False),
    sa.Column('purpose', sa.String(length=30), nullable=False),
    sa.Column('answer', sa.String(length=5), nullable=True),
    sa.Column('reasoning', sa.String(length=2000), nullable=False),
    sa.Column('confidence', sa.String(length=20), nullable=True),
    sa.Column('hint_level', sa.Integer(), nullable=False),
    sa.Column('repeat', sa.Boolean(), nullable=False),
    sa.Column('elapsed_seconds', sa.Integer(), nullable=True),
    sa.Column('timing_valid', sa.Boolean(), nullable=False),
    sa.Column('correct', sa.Boolean(), nullable=True),
    sa.Column('evaluation_status', sa.String(length=20), nullable=False),
    sa.Column('error_reason', sa.String(length=50), nullable=False),
    sa.Column('error_reason_source', sa.String(length=20), nullable=False),
    sa.Column('submitted_at', sa.DateTime(), nullable=False),
    sa.Column('wrong_question_id', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'submission_id', 'question_id', 'question_version', name='uq_exam_attempt_submission'),
    sa.UniqueConstraint('user_id', 'task_id', 'question_id', name='uq_exam_task_first_answer')
    )
    op.create_index(op.f('ix_exam_attempt_skill_id'), 'exam_attempt', ['skill_id'], unique=False)
    op.create_index(op.f('ix_exam_attempt_task_id'), 'exam_attempt', ['task_id'], unique=False)
    op.create_index(op.f('ix_exam_attempt_user_id'), 'exam_attempt', ['user_id'], unique=False)
    op.create_table('exam_plan',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('confirm_key', sa.String(length=100), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('target_snapshot', sa.JSON(), nullable=False),
    sa.Column('weekly_minutes', sa.JSON(), nullable=False),
    sa.Column('scope', sa.String(length=80), nullable=False),
    sa.Column('content_version', sa.String(length=80), nullable=False),
    sa.Column('rules_version', sa.String(length=20), nullable=False),
    sa.Column('week_start', sa.String(length=10), nullable=False),
    sa.Column('week_end', sa.String(length=10), nullable=False),
    sa.Column('week_snapshot', sa.JSON(), nullable=False),
    sa.Column('change_history', sa.JSON(), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'confirm_key', name='uq_exam_plan_confirmation')
    )
    op.create_index(op.f('ix_exam_plan_user_id'), 'exam_plan', ['user_id'], unique=False)
    op.create_index('uq_exam_active_plan', 'exam_plan', ['user_id'], unique=True, sqlite_where=sa.text("status = 'active'"), postgresql_where=sa.text("status = 'active'"))
    op.create_table('exam_task',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('plan_id', sa.Integer(), nullable=True),
    sa.Column('task_key', sa.String(length=200), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('skill_id', sa.String(length=50), nullable=False),
    sa.Column('scheduled_date', sa.String(length=10), nullable=False),
    sa.Column('original_due_date', sa.String(length=10), nullable=True),
    sa.Column('estimated_minutes', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('content', sa.JSON(), nullable=False),
    sa.Column('result_summary', sa.JSON(), nullable=False),
    sa.Column('started_at', sa.DateTime(), nullable=True),
    sa.Column('completed_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'task_key', name='uq_exam_task_key')
    )
    op.create_index(op.f('ix_exam_task_plan_id'), 'exam_task', ['plan_id'], unique=False)
    op.create_index(op.f('ix_exam_task_scheduled_date'), 'exam_task', ['scheduled_date'], unique=False)
    op.create_index(op.f('ix_exam_task_user_id'), 'exam_task', ['user_id'], unique=False)
    op.create_table('llm_usage_event',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False, comment='用户名'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='记账时间'),
    sa.Column('model', sa.String(length=100), nullable=False, comment='上游模型名'),
    sa.Column('purpose', sa.String(length=32), nullable=False, comment='chat/ask/generate/revise/review/grade/plan/pregen/lesson/analyze'),
    sa.Column('prompt_tokens', sa.Integer(), nullable=False),
    sa.Column('completion_tokens', sa.Integer(), nullable=False),
    sa.Column('total_tokens', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_llm_usage_event_created_at'), 'llm_usage_event', ['created_at'], unique=False)
    op.create_index(op.f('ix_llm_usage_event_user_id'), 'llm_usage_event', ['user_id'], unique=False)
    op.create_table('study_plans',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False, comment='用户标识'),
    sa.Column('plan_goal', sa.Text(), nullable=False, comment='计划目标'),
    sa.Column('today', sa.JSON(), nullable=False, comment='今日任务'),
    sa.Column('seven_day_plan', sa.JSON(), nullable=False, comment='7 天计划'),
    sa.Column('module_allocation', sa.JSON(), nullable=False, comment='模块时间分配'),
    sa.Column('checkpoints', sa.JSON(), nullable=False, comment='阶段检查点'),
    sa.Column('assumptions', sa.JSON(), nullable=False, comment='假设说明列表'),
    sa.Column('daily_execution', sa.JSON(), nullable=False, comment='每日执行指引'),
    sa.Column('follow_up_question', sa.Text(), nullable=False, comment='追问问题'),
    sa.Column('raw_llm_output', sa.Text(), nullable=False, comment='原始 LLM JSON 输出'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_study_plans_user_id'), 'study_plans', ['user_id'], unique=False)
    op.create_table('user_profiles',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False, comment='用户标识'),
    sa.Column('target_exam', sa.String(length=50), nullable=False, comment='目标考试类型'),
    sa.Column('target_region', sa.String(length=100), nullable=False, comment='目标地区/岗位方向'),
    sa.Column('exam_date', sa.String(length=10), nullable=True, comment='考试日期 YYYY-MM-DD'),
    sa.Column('days_to_exam', sa.Integer(), nullable=True, comment='距考试天数'),
    sa.Column('daily_available_minutes', sa.Integer(), nullable=True, comment='每日可学习分钟数'),
    sa.Column('current_stage', sa.String(length=20), nullable=False, comment='当前备考阶段'),
    sa.Column('strengths', sa.JSON(), nullable=False, comment='优势模块列表'),
    sa.Column('weaknesses', sa.JSON(), nullable=False, comment='薄弱模块列表'),
    sa.Column('high_frequency_error_reasons', sa.JSON(), nullable=False, comment='高频错因列表'),
    sa.Column('study_rhythm', sa.String(length=200), nullable=False, comment='学习节奏描述'),
    sa.Column('risk_flags', sa.JSON(), nullable=False, comment='风险提醒列表'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_user_profiles_user_id'), 'user_profiles', ['user_id'], unique=True)
    op.create_table('users',
    sa.Column('id', sa.String(length=50), nullable=False, comment='用户名（同时是主键）'),
    sa.Column('display_name', sa.String(length=50), nullable=False, comment='展示名'),
    sa.Column('password_hash', sa.String(length=255), nullable=False, comment='密码哈希'),
    sa.Column('is_active', sa.Boolean(), nullable=False, comment='是否启用'),
    sa.Column('is_platform_admin', sa.Boolean(), nullable=False, comment='是否平台维护者'),
    sa.Column('monthly_token_quota', sa.Integer(), nullable=True, comment='每月 token 额度；NULL 表示不限量'),
    sa.Column('token_used_month', sa.Integer(), nullable=False, comment='本月已用 token'),
    sa.Column('token_usage_month', sa.String(length=7), nullable=True, comment='用量所属月份 YYYY-MM（Asia/Shanghai）'),
    sa.Column('seeded_at', sa.DateTime(), nullable=True, comment='学习基线播种时间'),
    sa.Column('last_login_at', sa.DateTime(), nullable=True, comment='最后登录时间'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('wrong_questions',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('question', sa.Text(), nullable=False, comment='题目内容'),
    sa.Column('user_answer', sa.Text(), nullable=False, comment='用户答案'),
    sa.Column('correct_answer', sa.Text(), nullable=False, comment='正确答案'),
    sa.Column('module', sa.String(length=50), nullable=False, comment='所属模块'),
    sa.Column('error_reason', sa.String(length=50), nullable=False, comment='错误原因：知识点不熟/审题失误/计算错误/方法不当/时间分配不合理/选项辨析不清'),
    sa.Column('analysis', sa.Text(), nullable=False, comment='AI 分析结果'),
    sa.Column('avoidance_tip', sa.Text(), nullable=False, comment='下次避免方法'),
    sa.Column('correct_method', sa.Text(), nullable=False, comment='正确解题方法'),
    sa.Column('knowledge_point', sa.String(length=200), nullable=False, comment='知识点'),
    sa.Column('secondary_error_reasons', sa.JSON(), nullable=False, comment='次要错因列表'),
    sa.Column('similar_training', sa.JSON(), nullable=False, comment='同类训练建议'),
    sa.Column('next_review_date', sa.String(length=10), nullable=True, comment='下次复习日期 YYYY-MM-DD'),
    sa.Column('mastery_level', sa.Integer(), nullable=False, comment='掌握状态：0=未掌握,1=已复习,2=已掌握'),
    sa.Column('user_id', sa.String(length=50), nullable=False, comment='用户标识'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('ai_learning_review',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('is_weak', sa.Boolean(), nullable=False, comment='该用户是否在此卡上薄弱'),
    sa.Column('chunk_id', sa.Integer(), nullable=False, comment='知识卡 ID'),
    sa.Column('due_date', sa.String(length=10), nullable=False, comment='到期日期'),
    sa.Column('interval_days', sa.Integer(), nullable=False, comment='间隔天数'),
    sa.Column('review_count', sa.Integer(), nullable=False, comment='已复习次数'),
    sa.Column('last_reviewed_at', sa.String(length=10), nullable=True, comment='上次复习日期'),
    sa.Column('status', sa.String(length=20), nullable=False, comment='状态'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.ForeignKeyConstraint(['chunk_id'], ['ai_learning_chunk.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'chunk_id', name='uq_ai_learning_review_user_chunk')
    )
    op.create_index(op.f('ix_ai_learning_review_chunk_id'), 'ai_learning_review', ['chunk_id'], unique=False)
    op.create_index(op.f('ix_ai_learning_review_due_date'), 'ai_learning_review', ['due_date'], unique=False)
    op.create_index(op.f('ix_ai_learning_review_user_id'), 'ai_learning_review', ['user_id'], unique=False)
    op.create_table('custom_course_chunk',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('origin', sa.String(length=20), nullable=False),
    sa.Column('day', sa.Integer(), nullable=True),
    sa.Column('section_type', sa.String(length=20), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('anchor', sa.String(length=200), nullable=False),
    sa.Column('char_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.ForeignKeyConstraint(['course_id'], ['custom_course.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('course_id', 'anchor', name='uq_custom_course_chunk_anchor')
    )
    op.create_index(op.f('ix_custom_course_chunk_course_id'), 'custom_course_chunk', ['course_id'], unique=False)
    op.create_index(op.f('ix_custom_course_chunk_day'), 'custom_course_chunk', ['day'], unique=False)
    op.create_index(op.f('ix_custom_course_chunk_section_type'), 'custom_course_chunk', ['section_type'], unique=False)
    op.create_index(op.f('ix_custom_course_chunk_user_id'), 'custom_course_chunk', ['user_id'], unique=False)
    op.create_table('custom_course_lesson',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('day', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('lesson_markdown', sa.Text(), nullable=False),
    sa.Column('knowledge_points', sa.JSON(), nullable=False),
    sa.Column('quiz', sa.JSON(), nullable=False),
    sa.Column('quiz_spares', sa.JSON(), nullable=False),
    sa.Column('raw_llm_output', sa.Text(), nullable=False),
    sa.Column('error_message', sa.Text(), nullable=False),
    sa.Column('ai_review', sa.JSON(), nullable=False),
    sa.Column('ai_reviewed_at', sa.DateTime(), nullable=True),
    sa.Column('ai_review_model', sa.String(length=100), nullable=False),
    sa.Column('generating_started_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.ForeignKeyConstraint(['course_id'], ['custom_course.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('course_id', 'day', name='uq_custom_course_lesson_day')
    )
    op.create_index(op.f('ix_custom_course_lesson_course_id'), 'custom_course_lesson', ['course_id'], unique=False)
    op.create_index(op.f('ix_custom_course_lesson_user_id'), 'custom_course_lesson', ['user_id'], unique=False)
    op.create_table('custom_course_material',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('char_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.ForeignKeyConstraint(['course_id'], ['custom_course.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_custom_course_material_course_id'), 'custom_course_material', ['course_id'], unique=False)
    op.create_index(op.f('ix_custom_course_material_user_id'), 'custom_course_material', ['user_id'], unique=False)
    op.create_table('custom_course_progress',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('day', sa.Integer(), nullable=False),
    sa.Column('quiz_score', sa.Integer(), nullable=True),
    sa.Column('quiz_total', sa.Integer(), nullable=False),
    sa.Column('quiz_taken', sa.Boolean(), nullable=False),
    sa.Column('passed', sa.Boolean(), nullable=False),
    sa.Column('answers', sa.JSON(), nullable=False),
    sa.Column('studied_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.ForeignKeyConstraint(['course_id'], ['custom_course.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'course_id', 'day', name='uq_custom_course_progress_day')
    )
    op.create_index(op.f('ix_custom_course_progress_course_id'), 'custom_course_progress', ['course_id'], unique=False)
    op.create_index(op.f('ix_custom_course_progress_user_id'), 'custom_course_progress', ['user_id'], unique=False)
    op.create_table('custom_course_recall',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.String(length=50), nullable=False),
    sa.Column('course_id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Integer(), nullable=False),
    sa.Column('question_index', sa.Integer(), nullable=False),
    sa.Column('question', sa.Text(), nullable=False),
    sa.Column('answer', sa.Text(), nullable=False),
    sa.Column('due_date', sa.String(length=10), nullable=False),
    sa.Column('interval_days', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='创建时间'),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False, comment='更新时间'),
    sa.ForeignKeyConstraint(['course_id'], ['custom_course.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'course_id', 'day', 'question_index', name='uq_custom_course_recall_question')
    )
    op.create_index(op.f('ix_custom_course_recall_course_id'), 'custom_course_recall', ['course_id'], unique=False)
    op.create_index('ix_custom_course_recall_due', 'custom_course_recall', ['user_id', 'status', 'due_date'], unique=False)
    op.create_index(op.f('ix_custom_course_recall_user_id'), 'custom_course_recall', ['user_id'], unique=False)



def downgrade():
    # Frozen full baseline.
    op.drop_index(op.f('ix_custom_course_recall_user_id'), table_name='custom_course_recall')
    op.drop_index('ix_custom_course_recall_due', table_name='custom_course_recall')
    op.drop_index(op.f('ix_custom_course_recall_course_id'), table_name='custom_course_recall')
    op.drop_table('custom_course_recall')
    op.drop_index(op.f('ix_custom_course_progress_user_id'), table_name='custom_course_progress')
    op.drop_index(op.f('ix_custom_course_progress_course_id'), table_name='custom_course_progress')
    op.drop_table('custom_course_progress')
    op.drop_index(op.f('ix_custom_course_material_user_id'), table_name='custom_course_material')
    op.drop_index(op.f('ix_custom_course_material_course_id'), table_name='custom_course_material')
    op.drop_table('custom_course_material')
    op.drop_index(op.f('ix_custom_course_lesson_user_id'), table_name='custom_course_lesson')
    op.drop_index(op.f('ix_custom_course_lesson_course_id'), table_name='custom_course_lesson')
    op.drop_table('custom_course_lesson')
    op.drop_index(op.f('ix_custom_course_chunk_user_id'), table_name='custom_course_chunk')
    op.drop_index(op.f('ix_custom_course_chunk_section_type'), table_name='custom_course_chunk')
    op.drop_index(op.f('ix_custom_course_chunk_day'), table_name='custom_course_chunk')
    op.drop_index(op.f('ix_custom_course_chunk_course_id'), table_name='custom_course_chunk')
    op.drop_table('custom_course_chunk')
    op.drop_index(op.f('ix_ai_learning_review_user_id'), table_name='ai_learning_review')
    op.drop_index(op.f('ix_ai_learning_review_due_date'), table_name='ai_learning_review')
    op.drop_index(op.f('ix_ai_learning_review_chunk_id'), table_name='ai_learning_review')
    op.drop_table('ai_learning_review')
    op.drop_table('wrong_questions')
    op.drop_table('users')
    op.drop_index(op.f('ix_user_profiles_user_id'), table_name='user_profiles')
    op.drop_table('user_profiles')
    op.drop_index(op.f('ix_study_plans_user_id'), table_name='study_plans')
    op.drop_table('study_plans')
    op.drop_index(op.f('ix_llm_usage_event_user_id'), table_name='llm_usage_event')
    op.drop_index(op.f('ix_llm_usage_event_created_at'), table_name='llm_usage_event')
    op.drop_table('llm_usage_event')
    op.drop_index(op.f('ix_exam_task_user_id'), table_name='exam_task')
    op.drop_index(op.f('ix_exam_task_scheduled_date'), table_name='exam_task')
    op.drop_index(op.f('ix_exam_task_plan_id'), table_name='exam_task')
    op.drop_table('exam_task')
    op.drop_index('uq_exam_active_plan', table_name='exam_plan', sqlite_where=sa.text("status = 'active'"), postgresql_where=sa.text("status = 'active'"))
    op.drop_index(op.f('ix_exam_plan_user_id'), table_name='exam_plan')
    op.drop_table('exam_plan')
    op.drop_index(op.f('ix_exam_attempt_user_id'), table_name='exam_attempt')
    op.drop_index(op.f('ix_exam_attempt_task_id'), table_name='exam_attempt')
    op.drop_index(op.f('ix_exam_attempt_skill_id'), table_name='exam_attempt')
    op.drop_table('exam_attempt')
    op.drop_index('ix_custom_course_user_status', table_name='custom_course')
    op.drop_index(op.f('ix_custom_course_user_id'), table_name='custom_course')
    op.drop_index('ix_custom_course_user_created', table_name='custom_course')
    op.drop_index(op.f('ix_custom_course_status'), table_name='custom_course')
    op.drop_table('custom_course')
    op.drop_index(op.f('ix_ai_learning_seed_user_id'), table_name='ai_learning_seed')
    op.drop_index(op.f('ix_ai_learning_seed_course_slug'), table_name='ai_learning_seed')
    op.drop_table('ai_learning_seed')
    op.drop_index(op.f('ix_ai_learning_progress_user_id'), table_name='ai_learning_progress')
    op.drop_index(op.f('ix_ai_learning_progress_course_slug'), table_name='ai_learning_progress')
    op.drop_table('ai_learning_progress')
    op.drop_index(op.f('ix_ai_learning_generated_day_user_id'), table_name='ai_learning_generated_day')
    op.drop_index(op.f('ix_ai_learning_generated_day_day'), table_name='ai_learning_generated_day')
    op.drop_index(op.f('ix_ai_learning_generated_day_course_slug'), table_name='ai_learning_generated_day')
    op.drop_table('ai_learning_generated_day')
    op.drop_table('ai_learning_course')
    op.drop_index('uq_chunk_public_slug_day_anchor', table_name='ai_learning_chunk', sqlite_where=sa.text("owner_user_id = '__public__'"), postgresql_where=sa.text("owner_user_id = '__public__'"))
    op.drop_index('uq_chunk_owner_slug_day_anchor', table_name='ai_learning_chunk', sqlite_where=sa.text("owner_user_id <> '__public__'"), postgresql_where=sa.text("owner_user_id <> '__public__'"))
    op.drop_index(op.f('ix_ai_learning_chunk_section_type'), table_name='ai_learning_chunk')
    op.drop_index(op.f('ix_ai_learning_chunk_owner_user_id'), table_name='ai_learning_chunk')
    op.drop_index(op.f('ix_ai_learning_chunk_day'), table_name='ai_learning_chunk')
    op.drop_index(op.f('ix_ai_learning_chunk_course_slug'), table_name='ai_learning_chunk')
    op.drop_table('ai_learning_chunk')

